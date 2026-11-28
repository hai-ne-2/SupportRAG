"""Tạo và đọc artifact Knowledge Base riêng, không đụng corpus CSConDa."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import tempfile
import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from support_rag.core.io import sha256_file, write_json_atomic, write_jsonl_atomic
from support_rag.core.config import ROOT
from support_rag.core.models import Document
from support_rag.ingestion.artifacts import load_corpus, read_jsonl_objects
from support_rag.ingestion.chunking import (
    Chunk, ChunkingConfig, OffsetTokenizer, chunk_documents,
)
from support_rag.ingestion.document_loader import (
    DEFAULT_MAX_FILE_BYTES, SourceDocument, load_documents,
)


ARTIFACT_NAMES = ("documents.jsonl", "chunks.jsonl", "corpus.jsonl", "manifest.json")
KB_ID_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def _stable_hash(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _document_record(document: SourceDocument, kb_id: str) -> dict[str, Any]:
    doc_id = f"kb-{kb_id}-doc-{_stable_hash([kb_id, document.relative_path, document.sha256])}"
    return {
        "document_id": doc_id,
        "source_path": document.relative_path,
        "format": document.format,
        "size_bytes": document.size_bytes,
        "sha256": document.sha256,
        "text_units": [
            {"page_number": unit.page_number, "text": unit.text}
            for unit in document.text_units
        ],
    }


def _chunk_record(chunk: Chunk, document_id: str, config_hash: str, kb_id: str) -> dict[str, Any]:
    chunk_id = f"kb-{kb_id}-chunk-{_stable_hash([document_id, config_hash, chunk.chunk_index, chunk.char_start, chunk.char_end, chunk.text])}"
    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "source_path": chunk.source_path,
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "char_start": chunk.char_start,
        "char_end": chunk.char_end,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "page_numbers": list(chunk.page_numbers),
        "token_count": chunk.token_count,
        "overlap_tokens": chunk.overlap_tokens,
    }


def _validate_links(
    documents: list[dict[str, Any]], chunks: list[dict[str, Any]], corpus: list[dict[str, str]],
) -> None:
    document_ids = [record["document_id"] for record in documents]
    chunk_ids = [record["chunk_id"] for record in chunks]
    if len(document_ids) != len(set(document_ids)) or len(chunk_ids) != len(set(chunk_ids)):
        raise ValueError("Knowledge Base chứa ID tài liệu hoặc chunk bị trùng.")
    by_document = {record["document_id"]: record for record in documents}
    for record in chunks:
        document = by_document.get(record["document_id"])
        if document is None or document["source_path"] != record["source_path"]:
            raise ValueError("Chunk không ánh xạ đúng tài liệu nguồn.")
    if [{"doc_id": record["chunk_id"], "text": record["text"]} for record in chunks] != corpus:
        raise ValueError("Corpus không ánh xạ chính xác tới chunks.")


@dataclass(frozen=True)
class KnowledgeBase:
    """Snapshot đã kiểm tra; giữ metadata gốc và corpus theo đúng thứ tự file."""

    kb_id: str
    manifest: dict[str, Any]
    documents: tuple[dict[str, Any], ...]
    chunks: tuple[dict[str, Any], ...]
    corpus: tuple[Document, ...]


def _validate_manifest(manifest: Any, kb_id: str) -> None:
    """Chỉ nhận format đã hiểu; không dùng đường dẫn tùy ý lấy từ manifest."""
    if not isinstance(manifest, dict):
        raise ValueError("manifest.json phải chứa một JSON object.")
    if type(manifest.get("format_version")) is not int or manifest["format_version"] != 1:
        raise ValueError("manifest.json có format_version không được hỗ trợ.")
    if manifest.get("kb_id") != kb_id:
        raise ValueError("manifest.json có kb_id không khớp KB yêu cầu.")
    for field in ("files", "counts", "chunking", "tokenizer", "ingestion"):
        if not isinstance(manifest.get(field), dict):
            raise ValueError(f"manifest.json thiếu object {field} hợp lệ.")
    if set(manifest["files"]) != set(ARTIFACT_NAMES[:3]):
        raise ValueError("manifest.json phải khai báo đủ ba JSONL artifacts.")
    for name, record in manifest["files"].items():
        if (
            not isinstance(record, dict)
            or type(record.get("records")) is not int or record["records"] < 0
            or not isinstance(record.get("sha256"), str)
            or re.fullmatch(r"[a-f0-9]{64}", record["sha256"]) is None
        ):
            raise ValueError(f"manifest.json có records/sha256 không hợp lệ cho {name}.")
    for name in ("documents", "chunks", "corpus_documents", "duplicate_source_sha256_groups", "duplicate_chunk_text_groups"):
        count = manifest["counts"].get(name)
        if type(count) is not int or count < 0:
            raise ValueError(f"manifest.json có counts.{name} không hợp lệ.")
    size = manifest["chunking"].get("chunk_size")
    overlap = manifest["chunking"].get("chunk_overlap")
    if type(size) is not int or type(overlap) is not int or not 0 <= overlap < size:
        raise ValueError("manifest.json có cấu hình chunking không hợp lệ.")


def _validate_record_metadata(documents: list[dict[str, Any]], chunks: list[dict[str, Any]]) -> None:
    """Kiểm tra schema trước khi dùng IDs làm khóa; không chuẩn hóa text/metadata."""
    if not documents or not chunks:
        raise ValueError("Knowledge Base phải có documents và chunks không rỗng.")
    for records, filename, text_fields in (
        (documents, "documents.jsonl", ("document_id", "source_path", "sha256")),
        (chunks, "chunks.jsonl", ("chunk_id", "document_id", "source_path", "text")),
    ):
        for index, row in enumerate(records, 1):
            for field in text_fields:
                if not isinstance(row.get(field), str) or not row[field].strip():
                    raise ValueError(f"{filename}: bản ghi {index} thiếu chuỗi {field} hợp lệ.")
            path = PurePosixPath(row["source_path"])
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise ValueError(f"{filename}: source_path phải là đường dẫn tương đối an toàn.")
    for row in documents:
        if (
            row.get("format") not in ("pdf", "txt", "md")
            or type(row.get("size_bytes")) is not int or row["size_bytes"] < 0
            or re.fullmatch(r"[a-f0-9]{64}", row["sha256"]) is None
        ):
            raise ValueError("documents.jsonl: format/size_bytes/sha256 không hợp lệ.")
        units = row.get("text_units")
        if not isinstance(units, list) or not units:
            raise ValueError("documents.jsonl: text_units phải là danh sách không rỗng.")
        for index, unit in enumerate(units, 1):
            if not isinstance(unit, dict) or not isinstance(unit.get("text"), str) or "page_number" not in unit:
                raise ValueError("documents.jsonl: text_units thiếu text/page_number hợp lệ.")
            page = unit["page_number"]
            if (row["format"] == "pdf" and (type(page) is not int or page != index)) or (
                row["format"] != "pdf" and (page is not None or len(units) != 1)
            ):
                raise ValueError("documents.jsonl: page_number không khớp định dạng nguồn.")
    for row in chunks:
        for field in ("chunk_index", "char_start", "char_end", "token_count", "overlap_tokens"):
            if type(row.get(field)) is not int or row[field] < 0:
                raise ValueError(f"chunks.jsonl: {field} phải là số nguyên không âm.")
        pages = row.get("page_numbers")
        if (
            not isinstance(pages, list) or any(type(page) is not int or page < 1 for page in pages)
            or pages != sorted(set(pages))
            or "page_start" not in row or "page_end" not in row
            or any(row[field] is not None and type(row[field]) is not int for field in ("page_start", "page_end"))
            or row["page_start"] != (pages[0] if pages else None)
            or row["page_end"] != (pages[-1] if pages else None)
        ):
            raise ValueError("chunks.jsonl: metadata page_numbers/page_start/page_end không hợp lệ.")


def _validate_source_content(documents: list[dict[str, Any]], chunks: list[dict[str, Any]], manifest: dict[str, Any]) -> None:
    """Đối chiếu lát cắt nguồn đã lưu; không đọc lại PDF gốc hoặc gọi tokenizer."""
    by_document = {row["document_id"]: row for row in documents}
    indices: dict[str, list[int]] = {doc_id: [] for doc_id in by_document}
    for chunk in chunks:
        source = by_document[chunk["document_id"]]
        # Chunker ghép text_units bằng newline; giữ đúng quy ước artifact hiện tại.
        text = "\n".join(unit["text"] for unit in source["text_units"])
        start, end = chunk["char_start"], chunk["char_end"]
        if not 0 <= start < end <= len(text) or text[start:end] != chunk["text"]:
            raise ValueError("chunks.jsonl: text/char_start/char_end không khớp text_units nguồn.")
        pages = []
        cursor = 0
        for unit in source["text_units"]:
            unit_end = cursor + len(unit["text"])
            if unit["page_number"] is not None and unit["text"].strip() and start < unit_end and end > cursor:
                pages.append(unit["page_number"])
            cursor = unit_end + 1
        if chunk["page_numbers"] != pages:
            raise ValueError("chunks.jsonl: page_numbers không khớp vị trí trong tài liệu nguồn.")
        if not 0 < chunk["token_count"] <= manifest["chunking"]["chunk_size"] or not (
            0 <= chunk["overlap_tokens"] <= manifest["chunking"]["chunk_overlap"]
        ):
            raise ValueError("chunks.jsonl: token_count/overlap_tokens vượt cấu hình đã lưu.")
        indices[chunk["document_id"]].append(chunk["chunk_index"])
    if any(not values or values != list(range(len(values))) for values in indices.values()):
        raise ValueError("chunks.jsonl: chunk_index phải liên tục từ 0 cho từng document.")


def load_knowledge_base(
    kb_id: str, root: Path = ROOT / "data/runtime/knowledge_bases",
) -> KnowledgeBase:
    """Đọc KB format 1, fail khi hash/schema/liên kết sai; không ghi hoặc sửa artifact."""
    if not isinstance(kb_id, str) or not KB_ID_PATTERN.fullmatch(kb_id):
        raise ValueError("kb_id không hợp lệ; chỉ nhận a-z, 0-9, '_' hoặc '-' và bắt đầu bằng chữ thường.")
    directory = Path(root) / kb_id
    if Path(root).is_symlink() or directory.is_symlink():
        raise ValueError("Thư mục Knowledge Base không được là symlink.")
    if not directory.is_dir():
        raise FileNotFoundError(f"Không tìm thấy Knowledge Base {kb_id}: {directory}")
    for name in ARTIFACT_NAMES:
        path = directory / name
        if path.is_symlink():
            raise ValueError(f"Artifact Knowledge Base không được là symlink: {path}")
        if not path.is_file():
            raise FileNotFoundError(f"Thiếu artifact Knowledge Base: {path}")
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeError) as error:
        raise ValueError(f"manifest.json không phải JSON UTF-8 hợp lệ: {directory}") from error
    _validate_manifest(manifest, kb_id)
    for name in ARTIFACT_NAMES[:3]:
        if sha256_file(directory / name) != manifest["files"][name]["sha256"]:
            raise ValueError(f"SHA-256 không khớp manifest: {directory / name}")
    try:
        documents = list(read_jsonl_objects(directory / "documents.jsonl"))
        chunks = list(read_jsonl_objects(directory / "chunks.jsonl"))
        corpus = load_corpus(directory / "corpus.jsonl")
    except UnicodeError as error:
        raise ValueError(f"Artifact JSONL không phải UTF-8 hợp lệ: {directory}") from error
    _validate_record_metadata(documents, chunks)
    _validate_links(documents, chunks, [{"doc_id": doc.doc_id, "text": doc.text} for doc in corpus])
    _validate_source_content(documents, chunks, manifest)
    for name, rows in zip(ARTIFACT_NAMES[:3], (documents, chunks, corpus), strict=True):
        if len(rows) != manifest["files"][name]["records"]:
            raise ValueError(f"Số records không khớp manifest: {name}")
    counts = {
        "documents": len(documents), "chunks": len(chunks), "corpus_documents": len(corpus),
        "duplicate_source_sha256_groups": sum(count > 1 for count in Counter(row["sha256"] for row in documents).values()),
        "duplicate_chunk_text_groups": sum(count > 1 for count in Counter(row["text"] for row in chunks).values()),
    }
    if any(manifest["counts"][name] != count for name, count in counts.items()):
        raise ValueError("counts không khớp nội dung Knowledge Base.")
    fingerprint = _stable_hash([[row["source_path"], row["sha256"]] for row in documents])
    if manifest.get("input_fingerprint") != fingerprint:
        raise ValueError("input_fingerprint không khớp metadata nguồn.")
    return KnowledgeBase(kb_id, manifest, tuple(documents), tuple(chunks), corpus)


def _publish(directory: Path, target: Path) -> None:
    """Ghi staging xong mới thay bản cũ; phục hồi bản cũ nếu publish lỗi."""
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError(f"Đích Knowledge Base không phải thư mục an toàn: {target}")
    if target.is_dir() and all((target / name).is_file() for name in ARTIFACT_NAMES):
        if all(sha256_file(target / name) == sha256_file(directory / name) for name in ARTIFACT_NAMES):
            return
    backup: Path | None = None
    if target.exists():
        backup = target.with_name(f".{target.name}.backup-{uuid.uuid4().hex}")
        os.replace(target, backup)
    try:
        os.replace(directory, target)
    except Exception:
        if backup is not None:
            os.replace(backup, target)
        raise
    if backup is not None:
        shutil.rmtree(backup)


def build_knowledge_base(
    input_dir: Path,
    kb_id: str,
    output_root: Path,
    tokenizer: OffsetTokenizer,
    tokenizer_metadata: Mapping[str, Any],
    *,
    config: ChunkingConfig = ChunkingConfig(),
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, Any]:
    """Tạo bốn artifact tất định; metadata tokenizer do caller xác minh cung cấp."""
    if not KB_ID_PATTERN.fullmatch(kb_id):
        raise ValueError("kb_id phải bắt đầu bằng chữ thường và chỉ gồm a-z, 0-9, '_' hoặc '-'.")
    if not tokenizer_metadata or tokenizer_metadata.get("max_sequence_length") != tokenizer.model_max_length:
        raise ValueError("Thiếu metadata tokenizer hoặc giới hạn tokenizer không khớp.")
    input_path, root = Path(input_dir), Path(output_root)
    if root.is_symlink():
        raise ValueError("output_root không được là symlink.")
    source_root, output_parent = input_path.resolve(), root.resolve()
    if source_root.is_relative_to(output_parent) or output_parent.is_relative_to(source_root):
        raise ValueError("Input và output không được nằm trong nhau.")
    project_data = ROOT / "data"
    for protected in ("datasets", "experiments", "runtime/cache", "runtime/models", "runtime/uploads"):
        if output_parent.is_relative_to(project_data / protected):
            raise ValueError("Output không được ghi vào artifact hoặc dữ liệu dự án hiện có.")

    source_documents = load_documents(input_path, max_file_bytes=max_file_bytes)
    if not source_documents:
        raise ValueError("Thư mục đầu vào không có PDF/TXT/MD hợp lệ.")
    config_record = {"chunk_size": config.chunk_size, "chunk_overlap": config.chunk_overlap}
    tokenizer_record = dict(tokenizer_metadata)
    ingestion_record = {
        "document_loader_sha256": sha256_file(Path(__file__).with_name("document_loader.py")),
        "chunker_sha256": sha256_file(Path(__file__).with_name("chunking.py")),
        "pypdf_version": importlib.metadata.version("pypdf"),
    }
    config_hash = _stable_hash([config_record, tokenizer_record, ingestion_record])
    document_records = [_document_record(document, kb_id) for document in source_documents]
    documents_by_path = {record["source_path"]: record for record in document_records}
    chunk_records = [
        _chunk_record(chunk, documents_by_path[chunk.source_path]["document_id"], config_hash, kb_id)
        for chunk in chunk_documents(source_documents, tokenizer, config)
    ]
    corpus_records = [{"doc_id": chunk["chunk_id"], "text": chunk["text"]} for chunk in chunk_records]
    _validate_links(document_records, chunk_records, corpus_records)
    source_hashes = Counter(record["sha256"] for record in document_records)
    chunk_texts = Counter(record["text"] for record in chunk_records)

    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{kb_id}.staging-", dir=root))
    try:
        for name, records in (
            ("documents.jsonl", document_records),
            ("chunks.jsonl", chunk_records),
            ("corpus.jsonl", corpus_records),
        ):
            write_jsonl_atomic(staging / name, records)
        manifest: dict[str, Any] = {
            "format_version": 1,
            "kb_id": kb_id,
            "input_fingerprint": _stable_hash([
                [record["source_path"], record["sha256"]] for record in document_records
            ]),
            "chunking": config_record,
            "tokenizer": tokenizer_record,
            "ingestion": ingestion_record,
            "counts": {
                "documents": len(document_records),
                "chunks": len(chunk_records),
                "corpus_documents": len(corpus_records),
                "duplicate_source_sha256_groups": sum(count > 1 for count in source_hashes.values()),
                "duplicate_chunk_text_groups": sum(count > 1 for count in chunk_texts.values()),
            },
            "files": {
                name: {"records": len(records), "sha256": sha256_file(staging / name)}
                for name, records in (
                    ("documents.jsonl", document_records),
                    ("chunks.jsonl", chunk_records),
                    ("corpus.jsonl", corpus_records),
                )
            },
        }
        write_json_atomic(staging / "manifest.json", manifest)
        _publish(staging, root / kb_id)
        return manifest
    finally:
        if staging.exists():
            shutil.rmtree(staging)
