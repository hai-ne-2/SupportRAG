"""Kiểm tra artifact M8.1c chỉ với tài liệu tiếng Việt giả lập."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from support_rag.core.io import sha256_file
from support_rag.ingestion.artifacts import load_corpus
from support_rag.ingestion.chunking import ChunkingConfig
from support_rag.ingestion.document_loader import (
    DocumentLoadError, ExtractedText, SourceDocument, load_documents,
)
from support_rag.ingestion.knowledge_base import ARTIFACT_NAMES, build_knowledge_base


class FakeTokenizer:
    is_fast = True
    model_max_length = 512

    def __call__(self, text: str, **kwargs: Any) -> dict[str, Any]:
        offsets = [(match.start(), match.end()) for match in re.finditer(r"\w+|[^\w\s]", text)]
        result: dict[str, Any] = {
            "input_ids": list(range(len(offsets) + (2 if kwargs.get("add_special_tokens") else 0)))
        }
        if kwargs.get("return_offsets_mapping"):
            result["offset_mapping"] = offsets
        return result


TOKENIZER_META = {"model_id": "fake-test-only", "model_revision": "fixture-1", "max_sequence_length": 512}


@pytest.fixture
def meeting_dir(tmp_path: Path) -> Path:
    source = tmp_path / "meetings"
    source.mkdir()
    (source / "01_de_xuat.md").write_text(
        "# Họp đề xuất\nLan: Tôi đề xuất PostgreSQL cho hệ thống lưu trữ.\n"
        "Minh: Chúng ta cần thêm số liệu trước khi quyết định.\n"
        "Kết luận: Chưa có quyết định cuối cùng.\n", encoding="utf-8"
    )
    (source / "02_quyet_dinh.txt").write_text(
        "Cuộc họp quyết định kiến trúc.\n"
        "Lan: Nhóm chính thức chọn PostgreSQL làm cơ sở dữ liệu.\n"
        "Huy: Tôi nhận triển khai PostgreSQL và báo cáo tiến độ.\n", encoding="utf-8"
    )
    (source / "03_van_de.md").write_text(
        "# Họp vận hành\nNam: PostgreSQL gặp vấn đề connection pool khi tải tăng. "
        "Tôi đề xuất PgBouncer để giảm số kết nối. "
        "Giải pháp này chưa được duyệt và sẽ được xem lại vào tuần tới.\n",
        encoding="utf-8",
    )
    return source


def build(source: Path, output_root: Path, *, config: ChunkingConfig = ChunkingConfig(256, 32)) -> dict[str, Any]:
    return build_knowledge_base(source, "meeting_demo", output_root, FakeTokenizer(), TOKENIZER_META, config=config)


def rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def files(directory: Path) -> dict[str, bytes]:
    return {name: (directory / name).read_bytes() for name in ARTIFACT_NAMES}


def test_four_artifacts_schema_links_metadata_and_hashes(meeting_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "output"
    manifest = build(meeting_dir, root)
    directory = root / "meeting_demo"
    documents, chunks, corpus = (rows(directory / name) for name in ARTIFACT_NAMES[:3])

    assert {path.name for path in directory.iterdir()} == set(ARTIFACT_NAMES)
    assert len(documents) == manifest["counts"]["documents"] == 3
    assert len(chunks) == len(corpus) == manifest["counts"]["chunks"]
    assert manifest["counts"]["corpus_documents"] == len(corpus)
    assert manifest["chunking"] == {"chunk_size": 256, "chunk_overlap": 32}
    assert manifest["tokenizer"] == TOKENIZER_META
    assert len(manifest["ingestion"]["document_loader_sha256"]) == 64
    assert len(manifest["ingestion"]["chunker_sha256"]) == 64
    assert json.loads((directory / "manifest.json").read_text(encoding="utf-8")) == manifest
    assert all(manifest["files"][name]["sha256"] == sha256_file(directory / name) for name in ARTIFACT_NAMES[:3])

    paths = [doc["source_path"] for doc in documents]
    assert paths == ["01_de_xuat.md", "02_quyet_dinh.txt", "03_van_de.md"]
    assert all(not Path(path).is_absolute() for path in paths)
    assert all(doc["sha256"] == sha256_file(meeting_dir / doc["source_path"]) for doc in documents)
    assert all(set(doc) == {"document_id", "source_path", "format", "size_bytes", "sha256", "text_units"} for doc in documents)
    assert all(set(chunk) == {
        "chunk_id", "document_id", "source_path", "chunk_index", "text", "char_start", "char_end",
        "page_start", "page_end", "page_numbers", "token_count", "overlap_tokens"
    } for chunk in chunks)
    assert all(set(record) == {"doc_id", "text"} for record in corpus)
    by_doc = {doc["document_id"]: doc for doc in documents}
    assert len(by_doc) == 3
    assert len({chunk["chunk_id"] for chunk in chunks}) == len(chunks)
    for chunk, record in zip(chunks, corpus):
        assert chunk["document_id"] in by_doc
        assert chunk["source_path"] == by_doc[chunk["document_id"]]["source_path"]
        assert record == {"doc_id": chunk["chunk_id"], "text": chunk["text"]}
    assert [(doc.doc_id, doc.text) for doc in load_corpus(directory / "corpus.jsonl")] == [
        (record["doc_id"], record["text"]) for record in corpus
    ]


def test_meeting_content_and_speaker_risk_are_visible(meeting_dir: Path, tmp_path: Path) -> None:
    source = load_documents(meeting_dir)
    assert len(source) == 3
    assert "Lan: Nhóm chính thức chọn PostgreSQL" in source[1].text_units[0].text
    root = tmp_path / "output"
    build(meeting_dir, root, config=ChunkingConfig(23, 2))
    chunks = rows(root / "meeting_demo/chunks.jsonl")
    assert all(chunk["source_path"] in {doc.relative_path for doc in source} for chunk in chunks)
    assert any("Lan: Nhóm chính thức chọn PostgreSQL" in chunk["text"] for chunk in chunks)
    assert any("Huy: Tôi nhận triển khai PostgreSQL" in chunk["text"] for chunk in chunks)
    assert any("Nam: PostgreSQL gặp vấn đề connection pool" in chunk["text"] for chunk in chunks)
    assert any("PgBouncer" in chunk["text"] for chunk in chunks)
    # Với budget nhỏ, câu đề xuất của Nam có thể nằm trong chunk không còn nhãn người nói.
    assert any(
        "PgBouncer" in chunk["text"] and "Nam:" not in chunk["text"]
        for chunk in chunks
    )
    for document in source:
        own = [chunk for chunk in chunks if chunk["source_path"] == document.relative_path]
        original = document.text_units[0].text
        assert own[0]["text"] + "".join(
            original[own[index - 1]["char_end"]:chunk["char_end"]]
            for index, chunk in enumerate(own) if index
        ) == original


def test_repeat_build_is_byte_identical_and_does_not_replace(meeting_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "output"
    first_manifest = build(meeting_dir, root)
    first = files(root / "meeting_demo")
    sentinel = root / "meeting_demo/keep.txt"
    sentinel.write_text("không ghi đè bản cũ", encoding="utf-8")
    second_manifest = build(meeting_dir, root)
    assert first_manifest == second_manifest
    assert files(root / "meeting_demo") == first
    assert sentinel.read_text(encoding="utf-8") == "không ghi đè bản cũ"
    assert not list(root.glob(".meeting_demo.*"))


def test_changed_source_changes_only_its_document_and_chunk_ids(meeting_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "output"
    first = build(meeting_dir, root)
    old_documents = {row["source_path"]: row for row in rows(root / "meeting_demo/documents.jsonl")}
    old_chunks = {row["source_path"]: row["chunk_id"] for row in rows(root / "meeting_demo/chunks.jsonl")}
    (meeting_dir / "02_quyet_dinh.txt").write_text(
        (meeting_dir / "02_quyet_dinh.txt").read_text(encoding="utf-8") + "Huy: Tôi sẽ cập nhật kế hoạch.\n",
        encoding="utf-8",
    )
    second = build(meeting_dir, root)
    new_documents = {row["source_path"]: row for row in rows(root / "meeting_demo/documents.jsonl")}
    new_chunks = {row["source_path"]: row["chunk_id"] for row in rows(root / "meeting_demo/chunks.jsonl")}
    assert first["input_fingerprint"] != second["input_fingerprint"]
    for path in old_documents:
        assert (old_documents[path]["document_id"] != new_documents[path]["document_id"]) == (path == "02_quyet_dinh.txt")
        assert (old_chunks[path] != new_chunks[path]) == (path == "02_quyet_dinh.txt")


def test_changed_chunk_config_keeps_document_ids_but_changes_chunk_ids(meeting_dir: Path, tmp_path: Path) -> None:
    root = tmp_path / "output"
    first = build(meeting_dir, root, config=ChunkingConfig(256, 32))
    old_documents = rows(root / "meeting_demo/documents.jsonl")
    old_chunks = rows(root / "meeting_demo/chunks.jsonl")
    second = build(meeting_dir, root, config=ChunkingConfig(64, 8))
    assert rows(root / "meeting_demo/documents.jsonl") == old_documents
    assert first["input_fingerprint"] == second["input_fingerprint"]
    assert {row["chunk_id"] for row in old_chunks}.isdisjoint(
        {row["chunk_id"] for row in rows(root / "meeting_demo/chunks.jsonl")}
    )


def test_empty_or_invalid_input_never_publishes(tmp_path: Path) -> None:
    source, root = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    with pytest.raises(ValueError, match="không có PDF/TXT/MD"):
        build(source, root)
    assert not (root / "meeting_demo").exists()
    (source / "broken.txt").write_bytes(b"\xff\xfe")
    with pytest.raises(DocumentLoadError, match="UTF-8"):
        build(source, root)
    assert not (root / "meeting_demo").exists()


def test_staging_write_failure_preserves_old_output(meeting_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "output"
    build(meeting_dir, root)
    old = files(root / "meeting_demo")
    (meeting_dir / "02_quyet_dinh.txt").write_text("Nội dung mới.\n", encoding="utf-8")
    import support_rag.ingestion.knowledge_base as kb
    original_write = kb.write_jsonl_atomic

    def fail_on_chunk(path: Path, records: Any) -> None:
        if path.name == "chunks.jsonl":
            raise OSError("synthetic write failure")
        original_write(path, records)

    monkeypatch.setattr(kb, "write_jsonl_atomic", fail_on_chunk)
    with pytest.raises(OSError, match="synthetic write failure"):
        build(meeting_dir, root)
    assert files(root / "meeting_demo") == old
    assert not list(root.glob(".meeting_demo.staging-*"))


def test_publish_failure_rolls_back_old_output(meeting_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "output"
    build(meeting_dir, root)
    old = files(root / "meeting_demo")
    (meeting_dir / "02_quyet_dinh.txt").write_text("Nội dung mới.\n", encoding="utf-8")
    import support_rag.ingestion.knowledge_base as kb
    original_replace = kb.os.replace

    def fail_staging_publish(source: Path, target: Path) -> None:
        if ".staging-" in source.name:
            raise OSError("synthetic publish failure")
        original_replace(source, target)

    monkeypatch.setattr(kb.os, "replace", fail_staging_publish)
    with pytest.raises(OSError, match="synthetic publish failure"):
        build(meeting_dir, root)
    assert files(root / "meeting_demo") == old
    assert not list(root.glob(".meeting_demo.backup-*"))


def test_rejects_unsafe_ids_and_overlapping_paths(meeting_dir: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="kb_id"):
        build_knowledge_base(meeting_dir, "../escape", tmp_path / "output", FakeTokenizer(), TOKENIZER_META)
    with pytest.raises(ValueError, match="nằm trong nhau"):
        build(meeting_dir, meeting_dir / "nested")
    with pytest.raises(ValueError, match="nằm trong nhau"):
        build(tmp_path, meeting_dir)
    with pytest.raises(ValueError, match="tokenizer"):
        build_knowledge_base(meeting_dir, "meeting_demo", tmp_path / "output", FakeTokenizer(), {})


@pytest.mark.parametrize("protected", [
    "datasets/csconda/processed", "datasets/meeting_demo", "datasets/answer_eval",
    "experiments/results", "runtime/cache", "runtime/models", "runtime/uploads",
])
def test_rejects_project_artifact_output(meeting_dir: Path, protected: str) -> None:
    from support_rag.core.config import ROOT

    with pytest.raises(ValueError, match="artifact"):
        build(meeting_dir, ROOT / "data" / protected / "knowledge_bases")


def test_duplicate_source_content_is_reported_not_dropped(meeting_dir: Path, tmp_path: Path) -> None:
    (meeting_dir / "04_copy.txt").write_bytes((meeting_dir / "02_quyet_dinh.txt").read_bytes())
    root = tmp_path / "output"
    manifest = build(meeting_dir, root)
    assert manifest["counts"]["documents"] == 4
    assert manifest["counts"]["duplicate_source_sha256_groups"] == 1
    assert len({row["document_id"] for row in rows(root / "meeting_demo/documents.jsonl")}) == 4


def test_pdf_page_metadata_survives_artifact_mapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "source"
    source.mkdir()
    document = SourceDocument(
        relative_path="huong_dan.pdf", format="pdf", size_bytes=24, sha256="fixture-pdf",
        text_units=(
            ExtractedText("Điều kiện bảo hành gồm:", 1),
            ExtractedText("- Sản phẩm còn thời hạn bảo hành.", 2),
        ),
    )
    import support_rag.ingestion.knowledge_base as kb
    monkeypatch.setattr(kb, "load_documents", lambda *_args, **_kwargs: (document,))
    build(source, tmp_path / "output")
    target = tmp_path / "output/meeting_demo"
    doc = rows(target / "documents.jsonl")[0]
    chunk = rows(target / "chunks.jsonl")[0]
    assert [unit["page_number"] for unit in doc["text_units"]] == [1, 2]
    assert (chunk["page_start"], chunk["page_end"], chunk["page_numbers"]) == (1, 2, [1, 2])
    assert rows(target / "corpus.jsonl")[0]["doc_id"] == chunk["chunk_id"]


def test_id_collision_is_rejected_before_writing(meeting_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import support_rag.ingestion.knowledge_base as kb

    monkeypatch.setattr(kb, "_stable_hash", lambda _value: "same")
    root = tmp_path / "output"
    with pytest.raises(ValueError, match="ID.*trùng"):
        build(meeting_dir, root)
    assert not (root / "meeting_demo").exists()


def test_cli_help_is_offline_and_does_not_build() -> None:
    from scripts.build_knowledge_base import parse_args

    with pytest.raises(SystemExit) as error:
        parse_args(["--help"])
    assert error.value.code == 0
