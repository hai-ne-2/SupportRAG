"""Kiểm tra reader bằng artifact nhỏ trong tmp_path, không model hoặc dữ liệu gated."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from support_rag.core.io import sha256_file, write_json_atomic, write_jsonl_atomic
from support_rag.core.models import Document
from support_rag.ingestion.artifacts import read_jsonl_objects
from support_rag.ingestion.knowledge_base import ARTIFACT_NAMES, KnowledgeBase, load_knowledge_base


def refresh_manifest(directory: Path) -> None:
    """Cập nhật hash fixture để tests schema/liên kết không dừng sớm ở checksum."""
    path = directory / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for name in ARTIFACT_NAMES[:3]:
        manifest["files"][name] = {
            "sha256": sha256_file(directory / name),
            "records": sum(bool(line.strip()) for line in (directory / name).read_text(encoding="utf-8").splitlines()),
        }
    write_json_atomic(path, manifest)


def make_kb(root: Path, kb_id: str = "fixture") -> Path:
    """Hai tài liệu synthetic, ba chunks; PDF giả lập giữ hai trang đã trích xuất."""
    directory = root / kb_id
    page1, page2 = "Minh: Họp thử nghiệm.", "Nam: Chưa phê duyệt giải pháp."
    markdown = "# Ghi chú\nAn: Cần kiểm thử thêm.\n"
    documents = [
        {
            "document_id": "doc-pdf", "source_path": "hop/01.pdf", "format": "pdf",
            "size_bytes": 123, "sha256": hashlib.sha256(b"synthetic-pdf").hexdigest(),
            "text_units": [{"page_number": 1, "text": page1}, {"page_number": 2, "text": page2}],
        },
        {
            "document_id": "doc-md", "source_path": "02.md", "format": "md",
            "size_bytes": len(markdown.encode()), "sha256": hashlib.sha256(markdown.encode()).hexdigest(),
            "text_units": [{"page_number": None, "text": markdown}],
        },
    ]
    chunks = []
    for index, (doc, text, start, page, chunk_index) in enumerate([
        (documents[0], page1, 0, 1, 0),
        (documents[0], page2, len(page1) + 1, 2, 1),
        (documents[1], markdown, 0, None, 0),
    ]):
        chunks.append({
            "chunk_id": f"chunk-{index}", "document_id": doc["document_id"],
            "source_path": doc["source_path"], "chunk_index": chunk_index,
            "text": text, "char_start": start, "char_end": start + len(text),
            "page_start": page, "page_end": page, "page_numbers": [page] if page else [],
            "token_count": len(text.split()) + 3, "overlap_tokens": 0,
        })
    corpus = [{"doc_id": chunk["chunk_id"], "text": chunk["text"]} for chunk in chunks]
    for name, rows in zip(ARTIFACT_NAMES[:3], (documents, chunks, corpus), strict=True):
        write_jsonl_atomic(directory / name, rows)
    fingerprint = hashlib.sha256(json.dumps(
        [[doc["source_path"], doc["sha256"]] for doc in documents],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    write_json_atomic(directory / "manifest.json", {
        "format_version": 1, "kb_id": kb_id, "input_fingerprint": fingerprint,
        "chunking": {"chunk_size": 256, "chunk_overlap": 32},
        "tokenizer": {"model_id": "fake-only"}, "ingestion": {"pypdf_version": "fixture"},
        "counts": {"documents": 2, "chunks": 3, "corpus_documents": 3,
                   "duplicate_source_sha256_groups": 0, "duplicate_chunk_text_groups": 0},
        "files": {},
    })
    refresh_manifest(directory)
    return directory


@pytest.fixture
def kb_dir(tmp_path: Path) -> Path:
    return make_kb(tmp_path)


def test_load_preserves_order_text_metadata_and_bytes(kb_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = {name: (kb_dir / name).read_bytes() for name in ARTIFACT_NAMES}

    def forbidden(*args, **kwargs):
        pytest.fail("Reader không được ghi, đọc nguồn gốc hoặc chạy chunker.")

    for name in ("write_json_atomic", "write_jsonl_atomic", "load_documents", "chunk_documents"):
        monkeypatch.setattr(f"support_rag.ingestion.knowledge_base.{name}", forbidden)
    loaded = load_knowledge_base("fixture", kb_dir.parent)
    assert isinstance(loaded, KnowledgeBase) and loaded.kb_id == "fixture"
    assert loaded.documents == tuple(read_jsonl_objects(kb_dir / "documents.jsonl"))
    assert loaded.chunks == tuple(read_jsonl_objects(kb_dir / "chunks.jsonl"))
    assert loaded.manifest == json.loads(before["manifest.json"])
    assert loaded.corpus == tuple(Document(row["chunk_id"], row["text"]) for row in loaded.chunks)
    assert loaded.chunks[1]["page_numbers"] == [2]
    assert loaded.chunks[1]["document_id"] == loaded.documents[0]["document_id"]
    assert loaded.chunks[1]["source_path"] == "hop/01.pdf"
    assert loaded.chunks[2]["page_numbers"] == []
    assert before == {name: (kb_dir / name).read_bytes() for name in ARTIFACT_NAMES}


def test_multiple_kbs_and_missing_kb_do_not_create_directories(tmp_path: Path) -> None:
    for kb_id in ("alpha", "beta"):
        make_kb(tmp_path, kb_id)
        assert load_knowledge_base(kb_id, tmp_path).kb_id == kb_id
    with pytest.raises(FileNotFoundError, match="Không tìm thấy Knowledge Base"):
        load_knowledge_base("missing", tmp_path)
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize("kb_id", ["../escape", "/absolute", "", "Upper", None])
def test_invalid_kb_id_is_rejected(tmp_path: Path, kb_id) -> None:
    with pytest.raises(ValueError, match="kb_id"):
        load_knowledge_base(kb_id, tmp_path)


@pytest.mark.parametrize("name", ARTIFACT_NAMES)
def test_missing_artifact_is_named(kb_dir: Path, name: str) -> None:
    (kb_dir / name).unlink()
    with pytest.raises(FileNotFoundError, match=name):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("content", ["{", "[]", "null", "{}"])
def test_malformed_manifest(kb_dir: Path, content: str) -> None:
    (kb_dir / "manifest.json").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="manifest.json"):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize(("field", "value", "message"), [
    ("format_version", 2, "format_version"),
    ("format_version", True, "format_version"),
    ("kb_id", "another", "kb_id"),
    ("files", {}, "ba JSONL"),
    ("counts", [], "counts"),
    ("tokenizer", None, "tokenizer"),
    ("chunking", {"chunk_size": 32, "chunk_overlap": 32}, "chunking"),
    ("input_fingerprint", "incorrect", "input_fingerprint"),
])
def test_invalid_manifest_fields(kb_dir: Path, field: str, value, message: str) -> None:
    path = kb_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest[field] = value
    write_json_atomic(path, manifest)
    with pytest.raises(ValueError, match=message):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("name", ARTIFACT_NAMES[:3])
def test_hash_mismatch_is_named_and_not_repaired(kb_dir: Path, name: str) -> None:
    path = kb_dir / name
    changed = path.read_bytes() + b"\n"
    path.write_bytes(changed)
    with pytest.raises(ValueError, match=f"SHA-256.*{name}"):
        load_knowledge_base("fixture", kb_dir.parent)
    assert path.read_bytes() == changed


@pytest.mark.parametrize(("name", "content", "message"), [
    ("documents.jsonl", "{\n", "Invalid JSON"),
    ("chunks.jsonl", "[]\n", "Expected an object"),
    ("corpus.jsonl", '{"doc_id":"c","text":"x","extra":1}\n', "Unexpected corpus fields"),
    ("corpus.jsonl", '{"doc_id":"c","text":1}\n', "text must be a string"),
])
def test_invalid_jsonl_after_valid_checksum(kb_dir: Path, name: str, content: str, message: str) -> None:
    (kb_dir / name).write_text(content, encoding="utf-8")
    refresh_manifest(kb_dir)
    with pytest.raises(ValueError, match=message):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("name", ARTIFACT_NAMES[:3])
def test_duplicate_ids(kb_dir: Path, name: str) -> None:
    path = kb_dir / name
    rows = list(read_jsonl_objects(path))
    rows.append(rows[0])
    write_jsonl_atomic(path, rows)
    refresh_manifest(kb_dir)
    with pytest.raises(ValueError, match="trùng|duplicate"):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize(("name", "field", "value", "message"), [
    ("documents.jsonl", "document_id", [], "document_id"),
    ("documents.jsonl", "source_path", "/absolute.pdf", "source_path"),
    ("documents.jsonl", "text_units", [], "text_units"),
    ("chunks.jsonl", "document_id", "missing", "tài liệu nguồn"),
    ("chunks.jsonl", "source_path", "other.pdf", "tài liệu nguồn"),
    ("chunks.jsonl", "chunk_index", True, "chunk_index"),
    ("chunks.jsonl", "chunk_index", 9, "chunk_index"),
    ("chunks.jsonl", "char_end", 9999, "text_units nguồn"),
    ("chunks.jsonl", "page_numbers", [2], "metadata page_numbers"),
    ("chunks.jsonl", "token_count", 999, "token_count"),
    ("corpus.jsonl", "doc_id", "wrong-chunk", "Corpus không ánh xạ"),
    ("corpus.jsonl", "text", "Sai nội dung.", "Corpus không ánh xạ"),
])
def test_invalid_metadata_and_links(kb_dir: Path, name: str, field: str, value, message: str) -> None:
    path = kb_dir / name
    rows = list(read_jsonl_objects(path))
    rows[0][field] = value
    write_jsonl_atomic(path, rows)
    refresh_manifest(kb_dir)
    with pytest.raises(ValueError, match=message):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("kind", ["records", "counts", "sha256", "bool_count"])
def test_manifest_totals_and_hash_schema(kb_dir: Path, kind: str) -> None:
    path = kb_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    if kind == "records":
        manifest["files"]["chunks.jsonl"]["records"] += 1
    elif kind == "counts":
        manifest["counts"]["chunks"] += 1
    elif kind == "sha256":
        manifest["files"]["chunks.jsonl"]["sha256"] = "bad"
    else:
        manifest["counts"]["documents"] = True
    write_json_atomic(path, manifest)
    with pytest.raises(ValueError, match="records|counts|sha256"):
        load_knowledge_base("fixture", kb_dir.parent)


def test_corpus_order_must_match_chunks(kb_dir: Path) -> None:
    path = kb_dir / "corpus.jsonl"
    write_jsonl_atomic(path, list(reversed(list(read_jsonl_objects(path)))))
    refresh_manifest(kb_dir)
    with pytest.raises(ValueError, match="Corpus không ánh xạ"):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("corruption", ["text", "page"])
def test_consistent_chunk_and_corpus_still_require_valid_source(kb_dir: Path, corruption: str) -> None:
    """Corpus khớp chunk chưa đủ: chunk vẫn phải đúng text và trang của document."""
    chunks = list(read_jsonl_objects(kb_dir / "chunks.jsonl"))
    if corruption == "text":
        chunks[0]["text"] = "Nội dung bịa."
        chunks[0]["char_end"] = len(chunks[0]["text"])
    else:
        chunks[0].update(page_start=2, page_end=2, page_numbers=[2])
    write_jsonl_atomic(kb_dir / "chunks.jsonl", chunks)
    write_jsonl_atomic(kb_dir / "corpus.jsonl", [
        {"doc_id": row["chunk_id"], "text": row["text"]} for row in chunks
    ])
    refresh_manifest(kb_dir)
    with pytest.raises(ValueError, match="nguồn"):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("name", ["manifest.json", "documents.jsonl"])
def test_invalid_utf8_is_reported(kb_dir: Path, name: str) -> None:
    (kb_dir / name).write_bytes(b"\xff")
    if name != "manifest.json":
        path = kb_dir / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["files"][name]["sha256"] = sha256_file(kb_dir / name)
        write_json_atomic(path, manifest)
    with pytest.raises(ValueError, match="UTF-8"):
        load_knowledge_base("fixture", kb_dir.parent)


@pytest.mark.parametrize("target", ["directory", "artifact"])
def test_reader_rejects_symlinks(kb_dir: Path, target: str) -> None:
    if target == "directory":
        (kb_dir.parent / "alias").symlink_to(kb_dir, target_is_directory=True)
        kb_id = "alias"
    else:
        path = kb_dir / "corpus.jsonl"
        moved = path.with_suffix(".backup")
        path.rename(moved)
        path.symlink_to(moved)
        kb_id = "fixture"
    with pytest.raises(ValueError, match="symlink"):
        load_knowledge_base(kb_id, kb_dir.parent)
