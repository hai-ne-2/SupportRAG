"""M9.2: upload/build KB qua HTTP bằng tài liệu và model giả trong tmp_path."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_knowledge_base import FakeTokenizer
from test_knowledge_base_answer_api import FakeLLM
from test_knowledge_base_api import FakeReranker
from test_knowledge_base_embeddings import FakeEncoder, MODEL
from test_document_loader import write_pdf
from test_online_api import make_service
from support_rag.api import create_app
from support_rag.ingestion.knowledge_base import load_knowledge_base
from support_rag.services import kb_management, resources
from support_rag.services.answer import AnswerService, KnowledgeBaseAnswerService
from support_rag.services.kb_management import KBConflictError, KnowledgeBaseManagementService
from support_rag.services.resources import KnowledgeBaseServiceManager


class FakeKBRepository:
    """Test double cho metadata; integration tests PostgreSQL chạy riêng."""

    def __init__(self):
        self.records = {}

    def get(self, kb_id):
        return self.records.get(kb_id)

    def list(self):
        return list(self.records.values())

    def create(self, record):
        self.records[record.kb_id] = record

    @contextmanager
    def lock(self, kb_id):
        record = self.get(kb_id)

        class Session:
            def add(self, document):
                record.documents.append(document)

        yield Session(), record

    def transition(self, kb_id, old, new, *, error_code=None, manifest_sha256=None):
        record = self.get(kb_id)
        if record is None or record.status not in old:
            return False
        record.status, record.error_code = new, error_code
        record.manifest_sha256 = manifest_sha256
        return True

    def close(self):
        pass


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    kb_root, upload_root, cache_root = (tmp_path / name for name in ("kbs", "uploads", "cache"))
    management = KnowledgeBaseManagementService(kb_root, upload_root, cache_root, repository=FakeKBRepository())
    model = tmp_path / "model"
    model.mkdir()
    for name in ("tokenizer.json", "tokenizer_config.json", "sentence_bert_config.json"):
        (model / name).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(kb_management, "OnlineSettings", lambda: type("Options", (), {"dense_model_dir": model})())
    monkeypatch.setattr(kb_management, "load_e5_tokenizer", lambda _: FakeTokenizer())
    encoder = FakeEncoder()
    encodes = []

    def prepare(kb_id, **kwargs):
        result = resources.cache_knowledge_base_embeddings(
            kb_id, lambda: encoder, MODEL, kb_root=kwargs["kb_root"],
            cache_root=kwargs["cache_root"], batch_size=kwargs["batch_size"],
        )
        encodes.append(result.cache_hit)
        return result

    monkeypatch.setattr(kb_management, "prepare_knowledge_base_embeddings", prepare)
    monkeypatch.setattr(resources, "_local_e5_metadata", lambda *args: MODEL)
    monkeypatch.setattr(resources, "_load_local_e5", lambda *args: encoder)
    monkeypatch.setattr(resources, "validate_local_checkpoint", lambda *args: {})
    monkeypatch.setattr(resources, "load_cross_encoder", lambda *args, **kwargs: FakeReranker())

    def loader(kb_id, **kwargs):
        return resources.load_knowledge_base_service(kb_id, cache_root=cache_root, **kwargs)

    manager = KnowledgeBaseServiceManager(kb_root=kb_root, loader=loader)
    legacy, *_ = make_service()
    llm = FakeLLM()
    app = create_app(
        lambda: legacy, lambda current: AnswerService(current, llm), lambda _: manager,
        lambda current, _: KnowledgeBaseAnswerService(current, llm, allow_external_context=True),
        lambda _: management,
    )
    return management, manager, app, llm, encodes, kb_root, upload_root


def test_create_upload_build_search_answer_and_isolation(setup):
    management, _, app, llm, encodes, kb_root, uploads = setup
    with TestClient(app) as client:
        assert client.post("/knowledge-bases", json={"kb_id": "meeting_full"}).status_code == 409
        assert client.post("/knowledge-bases", json={"kb_id": "mykb"}).status_code == 201
        assert client.get("/knowledge-bases/mykb").json()["status"] == "CREATED"
        assert client.post("/knowledge-bases/mykb/search", json={"query": "Hỏi"}).status_code == 409
        files = [
            ("files", ("a.md", "# Cuộc họp\nNam: Tôi đề xuất PgBouncer.\n".encode(), "text/markdown")),
            ("files", ("b.txt", "Minh: Nhóm đã phê duyệt thử nghiệm.\n".encode(), "text/plain")),
        ]
        uploaded = client.post("/knowledge-bases/mykb/documents", files=files)
        assert uploaded.status_code == 200
        assert uploaded.json()["status"] == "UPLOADED"
        assert [d["name"] for d in uploaded.json()["documents"]] == ["a.md", "b.txt"]
        assert client.post("/knowledge-bases/mykb/answer", json={"query": "Ai?"}).status_code == 409
        built = client.post("/knowledge-bases/mykb/build")
        assert built.status_code == 200, built.text
        assert built.json()["status"] == "READY"
        assert len(load_knowledge_base("mykb", kb_root).chunks) >= 2
        assert encodes == [False]
        assert client.post("/knowledge-bases/mykb/build").status_code == 409
        assert len([row for row in client.get("/knowledge-bases").json() if row["kb_id"] == "mykb"]) == 1
        for method in ("bm25", "dense", "hybrid", "reranker"):
            found = client.post("/knowledge-bases/mykb/search", json={
                "query": "Ai đề xuất PgBouncer?", "method": method, "top_k": 2,
            })
            assert found.status_code == 200, found.text
            assert all(row["source_path"] in ("a.md", "b.txt") for row in found.json()["results"])
        answered = client.post("/knowledge-bases/mykb/answer", json={
            "query": "Ai đề xuất PgBouncer?", "method": "hybrid", "top_k": 2,
        })
        assert answered.status_code == 200, answered.text
        body = answered.json()
        assert body["citations"][0]["chunk_id"] in body["prompt_chunk_ids"]
        assert body["citations"][0]["source_path"] in ("a.md", "b.txt")
        assert len(llm.calls) == 1
        assert len(management.get("mykb")["documents"]) == 2
        assert client.post("/knowledge-bases/other/search", json={"query": "Hỏi"}).status_code == 404
    assert (uploads / "mykb/documents/a.md").is_file()


@pytest.mark.parametrize("name,data", [
    ("../escape.txt", b"text"), ("x.pdf", b"not a pdf"),
    ("bad.txt", b"\xff"), ("empty.md", b""), ("bad.exe", b"text"),
])
def test_invalid_upload_is_atomic(setup, name, data):
    management, _, app, _, _, _, uploads = setup
    with TestClient(app) as client:
        client.post("/knowledge-bases", json={"kb_id": "alpha"})
        response = client.post("/knowledge-bases/alpha/documents", files=[
            ("files", ("good.txt", "Nội dung hợp lệ".encode(), "text/plain")),
            ("files", (name, data, "application/octet-stream")),
        ])
        assert response.status_code == 422
        assert client.get("/knowledge-bases/alpha").json()["status"] == "CREATED"
        assert list((uploads / "alpha/documents").iterdir()) == []


def test_reject_duplicate_and_missing_kb(setup):
    _, _, app, _, _, _, uploads = setup
    with TestClient(app) as client:
        assert client.post("/knowledge-bases", json={"kb_id": "../bad"}).status_code == 422
        assert client.post("/knowledge-bases/unknown/documents", files={
            "files": ("x.txt", "Xin chào".encode())
        }).status_code == 404
        assert client.post("/knowledge-bases/unknown/build").status_code == 404
        assert client.get("/knowledge-bases/unknown").status_code == 404
        assert client.post("/knowledge-bases", json={"kb_id": "alpha"}).status_code == 201
        assert client.post("/knowledge-bases", json={"kb_id": "alpha"}).status_code == 409
        assert client.post("/knowledge-bases/alpha/documents", files={
            "files": ("x.txt", "Xin chào".encode())
        }).status_code == 200
        assert client.post("/knowledge-bases/alpha/documents", files={
            "files": ("x.txt", "Khác".encode())
        }).status_code == 409
    assert (uploads / "alpha/documents/x.txt").read_bytes() == "Xin chào".encode()


def test_pdf_with_text_layer_upload_keeps_page_metadata(setup, tmp_path):
    _, _, app, _, _, kb_root, _ = setup
    pdf = write_pdf(tmp_path / "notes.pdf", ("First page", "Second page"))
    with TestClient(app) as client:
        client.post("/knowledge-bases", json={"kb_id": "pdfkb"})
        assert client.post("/knowledge-bases/pdfkb/documents", files={
            "files": ("notes.pdf", pdf, "application/pdf")
        }).status_code == 200
        assert client.post("/knowledge-bases/pdfkb/build").status_code == 200
        result = client.post("/knowledge-bases/pdfkb/search", json={
            "query": "First page", "method": "bm25", "top_k": 1,
        })
        assert result.status_code == 200
        assert result.json()["results"][0]["page_numbers"]
    assert [unit["page_number"] for unit in load_knowledge_base("pdfkb", kb_root).documents[0]["text_units"]] == [1, 2]


def test_upload_limits_and_symlink_rejected(setup, monkeypatch):
    management, _, app, _, _, _, uploads = setup
    with TestClient(app) as client:
        client.post("/knowledge-bases", json={"kb_id": "alpha"})
        monkeypatch.setattr(kb_management, "MAX_FILES_PER_REQUEST", 1)
        assert client.post("/knowledge-bases/alpha/documents", files=[
            ("files", ("a.txt", b"a")), ("files", ("b.txt", b"b")),
        ]).status_code == 422
        monkeypatch.setattr(kb_management, "DEFAULT_MAX_FILE_BYTES", 3)
        assert client.post("/knowledge-bases/alpha/documents", files={
            "files": ("large.txt", b"four")
        }).status_code == 422
        assert not management.get("alpha")["documents"]
        target = uploads / "alpha/documents/private.txt"
        target.symlink_to(uploads / "alpha/state.json")
        assert client.post("/knowledge-bases/alpha/documents", files={
            "files": ("safe.txt", b"ok")
        }).status_code == 422
        assert not (uploads / "alpha/documents/safe.txt").exists()


def test_failed_build_keeps_unpublished_and_can_retry(setup, monkeypatch):
    management, _, app, _, _, kb_root, _ = setup
    original = kb_management.prepare_knowledge_base_embeddings
    monkeypatch.setattr(kb_management, "prepare_knowledge_base_embeddings", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("synthetic")))
    with TestClient(app) as client:
        client.post("/knowledge-bases", json={"kb_id": "alpha"})
        client.post("/knowledge-bases/alpha/documents", files={"files": ("x.txt", b"Noi dung hop le")})
        assert client.post("/knowledge-bases/alpha/build").status_code == 503
        assert client.get("/knowledge-bases/alpha").json()["status"] == "FAILED"
        assert client.post("/knowledge-bases/alpha/search", json={"query": "Noi dung"}).status_code == 409
        assert not (kb_root / "alpha").exists()
        monkeypatch.setattr(kb_management, "prepare_knowledge_base_embeddings", original)
        assert client.post("/knowledge-bases/alpha/build").status_code == 200
        assert client.get("/knowledge-bases/alpha").json()["status"] == "READY"


def test_missing_local_model_fails_clearly_without_publishing(setup, monkeypatch):
    _, _, app, _, _, kb_root, _ = setup
    monkeypatch.setattr(kb_management, "load_e5_tokenizer", lambda *_: (_ for _ in ()).throw(FileNotFoundError("local model")))
    with TestClient(app) as client:
        client.post("/knowledge-bases", json={"kb_id": "alpha"})
        client.post("/knowledge-bases/alpha/documents", files={"files": ("x.txt", b"Valid text")})
        response = client.post("/knowledge-bases/alpha/build")
        assert response.status_code == 503
        assert "Local model" in response.json()["detail"]
        assert client.get("/knowledge-bases/alpha").json()["status"] == "FAILED"
        assert not (kb_root / "alpha").exists()


def test_parallel_build_rejected(setup, monkeypatch):
    management, _, _, _, _, kb_root, _ = setup
    management.create("alpha")
    from io import BytesIO
    management.upload("alpha", [("x.txt", BytesIO("Nội dung hợp lệ".encode()))])
    entered, release = threading.Event(), threading.Event()
    original = kb_management.prepare_knowledge_base_embeddings

    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=10)
        return original(*args, **kwargs)

    monkeypatch.setattr(kb_management, "prepare_knowledge_base_embeddings", slow)
    errors = []

    def worker():
        try:
            management.build("alpha")
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=worker)
    thread.start()
    assert entered.wait(timeout=10)
    assert management.get("alpha")["status"] == "BUILDING"
    with pytest.raises(KBConflictError):
        management.build("alpha")
    release.set()
    thread.join(timeout=10)
    assert not errors and management.get("alpha")["status"] == "READY"
    assert (kb_root / "alpha").is_dir()
