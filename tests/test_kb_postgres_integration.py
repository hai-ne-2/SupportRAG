"""M9.3B: chỉ ghi trên supportrag_test; tài liệu/model dùng fixture synthetic."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select

from test_knowledge_base import FakeTokenizer
from test_knowledge_base_api import FakeReranker
from test_knowledge_base_embeddings import FakeEncoder, MODEL
from test_storage_foundation import postgres_test_engine
from test_online_api import make_service
from support_rag.api import create_app
from support_rag.core.io import sha256_file
from support_rag.services import kb_management, resources
from support_rag.services.kb_management import KBConflictError, KBNotReadyError, KnowledgeBaseManagementService
from support_rag.services.resources import KnowledgeBaseServiceManager
from support_rag.storage.kb_repository import KBRepository
from support_rag.storage.models import DocumentRecord, KnowledgeBaseRecord


@pytest.fixture
def pg_setup(postgres_test_engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with KBRepository(postgres_test_engine).sessions() as session:
        before = set(session.scalars(select(KnowledgeBaseRecord.kb_id)))
    kb_root, upload_root, cache_root = (tmp_path / name for name in ("kbs", "uploads", "cache"))
    model = tmp_path / "model"
    model.mkdir()
    for name in ("tokenizer.json", "tokenizer_config.json", "sentence_bert_config.json"):
        (model / name).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(kb_management, "OnlineSettings", lambda: type("Options", (), {"dense_model_dir": model})())
    monkeypatch.setattr(kb_management, "load_e5_tokenizer", lambda _: FakeTokenizer())
    encoder = FakeEncoder()

    def prepare(kb_id, **kwargs):
        return resources.cache_knowledge_base_embeddings(
            kb_id, lambda: encoder, MODEL, kb_root=kwargs["kb_root"],
            cache_root=kwargs["cache_root"], batch_size=kwargs["batch_size"],
        )

    monkeypatch.setattr(kb_management, "prepare_knowledge_base_embeddings", prepare)
    monkeypatch.setattr(resources, "_local_e5_metadata", lambda *args: MODEL)
    monkeypatch.setattr(resources, "_load_local_e5", lambda *args: encoder)
    monkeypatch.setattr(resources, "validate_local_checkpoint", lambda *args: {})
    monkeypatch.setattr(resources, "load_cross_encoder", lambda *args, **kwargs: FakeReranker())

    def loader(kb_id, **kwargs):
        return resources.load_knowledge_base_service(kb_id, cache_root=cache_root, **kwargs)

    manager = KnowledgeBaseServiceManager(kb_root=kb_root, loader=loader)
    service = KnowledgeBaseManagementService(kb_root, upload_root, cache_root,
                                             repository=KBRepository(postgres_test_engine),
                                             retrieval_manager=manager)
    yield service, manager, kb_root, upload_root, cache_root
    manager.close()
    with KBRepository(postgres_test_engine).sessions.begin() as session:
        created = set(session.scalars(select(KnowledgeBaseRecord.kb_id))) - before
        if created:
            session.execute(delete(DocumentRecord).where(DocumentRecord.kb_id.in_(created)))
            session.execute(delete(KnowledgeBaseRecord).where(KnowledgeBaseRecord.kb_id.in_(created)))


def test_postgres_lifecycle_restart_and_four_retrievers(pg_setup, postgres_test_engine):
    service, manager, kb_root, upload_root, cache_root = pg_setup
    assert service.create("pg_lifecycle")["status"] == "CREATED"
    assert service.upload("pg_lifecycle", [("notes.md", BytesIO(
        "# Họp nhóm\nNam: Tôi đề xuất PgBouncer.\n".encode()
    ))])["status"] == "UPLOADED"
    assert not (upload_root / "pg_lifecycle/state.json").exists()
    assert service.build("pg_lifecycle")["status"] == "READY"
    service.require_ready("pg_lifecycle")
    with KBRepository(postgres_test_engine).sessions() as session:
        row = session.get(KnowledgeBaseRecord, "pg_lifecycle")
        assert row.kind == "managed" and row.manifest_sha256 == sha256_file(kb_root / "pg_lifecycle/manifest.json")
        doc = session.scalar(select(DocumentRecord).where(DocumentRecord.kb_id == "pg_lifecycle"))
        assert doc is not None and doc.relative_path == "notes.md" and doc.artifact_document_id
    restarted = KnowledgeBaseManagementService(kb_root, upload_root, cache_root,
                                                repository=KBRepository(postgres_test_engine),
                                                retrieval_manager=manager)
    assert restarted.reconcile_startup()["failed"] == 0
    assert restarted.get("pg_lifecycle")["status"] == "READY"
    for method in ("bm25", "dense", "hybrid", "reranker"):
        result = manager.search("pg_lifecycle", "Ai đề xuất PgBouncer?", method, 1)
        assert result.results and result.results[0].source_path == "notes.md"


def test_postgres_upload_rollback_and_reconcile(pg_setup, postgres_test_engine, monkeypatch):
    service, _, kb_root, upload_root, cache_root = pg_setup
    service.create("pg_recovery")

    def fail_insert(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO documents"):
            raise RuntimeError("synthetic database failure")

    event.listen(postgres_test_engine, "before_cursor_execute", fail_insert)
    try:
        with pytest.raises(RuntimeError, match="synthetic database failure"):
            service.upload("pg_recovery", [("x.txt", BytesIO(b"Valid content"))])
    finally:
        event.remove(postgres_test_engine, "before_cursor_execute", fail_insert)
    assert service.get("pg_recovery")["status"] == "CREATED"
    assert service.get("pg_recovery")["documents"] == []
    assert not (upload_root / "pg_recovery/documents/x.txt").exists()

    service.upload("pg_recovery", [("x.txt", BytesIO(b"Valid content"))])
    monkeypatch.setattr(kb_management, "prepare_knowledge_base_embeddings",
                        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("synthetic encode failure")))
    with pytest.raises(RuntimeError, match="synthetic encode failure"):
        service.build("pg_recovery")
    assert service.get("pg_recovery")["status"] == "FAILED"
    assert not (kb_root / "pg_recovery").exists()
    assert service.repository.transition("pg_recovery", ("FAILED",), "BUILDING")
    assert service.reconcile_startup()["failed"] == 1
    assert service.get("pg_recovery")["status"] == "FAILED"
    with pytest.raises(KBNotReadyError):
        service.require_ready("pg_recovery")


def test_legacy_state_import_is_idempotent(pg_setup):
    service, _, _, upload_root, _ = pg_setup
    documents = upload_root / "legacy_pg/documents"
    documents.mkdir(parents=True)
    (documents / "old.md").write_text("# Cuộc họp\nNội dung synthetic hợp lệ.", encoding="utf-8")
    state = upload_root / "legacy_pg/state.json"
    original = '{"kb_id":"legacy_pg","status":"UPLOADED","error":null}\n'
    state.write_text(original, encoding="utf-8")
    assert service.reconcile_startup()["imported"] == 1
    assert service.reconcile_startup()["imported"] == 0
    assert service.get("legacy_pg")["status"] == "UPLOADED"
    assert len(service.get("legacy_pg")["documents"]) == 1
    assert state.read_text(encoding="utf-8") == original


def test_cross_instance_build_claim_and_missing_cache(pg_setup, postgres_test_engine, monkeypatch):
    service, manager, kb_root, upload_root, cache_root = pg_setup
    service.create("pg_parallel")
    service.upload("pg_parallel", [("note.txt", BytesIO(b"Synthetic meeting notes"))])
    other = KnowledgeBaseManagementService(kb_root, upload_root, cache_root,
                                           repository=KBRepository(postgres_test_engine),
                                           retrieval_manager=manager)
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
            service.build("pg_parallel")
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=worker)
    thread.start()
    assert entered.wait(timeout=10)
    assert other.get("pg_parallel")["status"] == "BUILDING"
    with pytest.raises(KBConflictError):
        other.build("pg_parallel")
    release.set()
    thread.join(timeout=10)
    assert not errors and service.get("pg_parallel")["status"] == "READY"
    cache = cache_root / "pg_parallel"
    hidden = cache_root / "hidden_pg_parallel"
    cache.rename(hidden)
    with pytest.raises(KBNotReadyError):
        other.require_ready("pg_parallel")
    assert service.get("pg_parallel")["status"] == "FAILED"
    hidden.rename(cache)


def test_orphan_upload_is_quarantined_without_deletion(pg_setup):
    service, _, _, upload_root, _ = pg_setup
    service.create("pg_orphan")
    orphan = upload_root / "pg_orphan/documents/note.txt"
    orphan.write_bytes(b"Uncommitted synthetic upload")
    assert service.reconcile_startup()["imported"] == 0
    assert service.get("pg_orphan")["status"] == "FAILED"
    assert not orphan.exists()
    quarantined = list((upload_root / "pg_orphan/.orphaned").iterdir())
    assert len(quarantined) == 1 and quarantined[0].read_bytes() == b"Uncommitted synthetic upload"
    assert service.upload("pg_orphan", [("note.txt", BytesIO(b"New valid synthetic upload"))])["status"] == "UPLOADED"


def test_http_lifecycle_uses_postgres_without_llm(pg_setup):
    service, manager, _, _, _ = pg_setup
    legacy, *_ = make_service()
    app = create_app(
        loader=lambda: legacy, answer_factory=lambda _: None,
        kb_manager_factory=lambda _: manager, kb_answer_factory=lambda *_: None,
        kb_management_factory=lambda _: service,
    )
    with TestClient(app) as client:
        assert client.post("/knowledge-bases", json={"kb_id": "pg_http"}).status_code == 201
        uploaded = client.post("/knowledge-bases/pg_http/documents", files={
            "files": ("notes.md", "# Họp\nLan đề xuất sửa giao diện.".encode(), "text/markdown"),
        })
        assert uploaded.status_code == 200 and uploaded.json()["status"] == "UPLOADED"
        built = client.post("/knowledge-bases/pg_http/build")
        assert built.status_code == 200 and built.json()["status"] == "READY"
        assert client.get("/knowledge-bases/pg_http").json()["managed"] is True
        assert any(row["kb_id"] == "pg_http" for row in client.get("/knowledge-bases").json())
        searched = client.post("/knowledge-bases/pg_http/search", json={
            "query": "Ai đề xuất sửa giao diện?", "method": "hybrid", "top_k": 1,
        })
        assert searched.status_code == 200 and searched.json()["results"][0]["source_path"] == "notes.md"
        assert client.post("/knowledge-bases/pg_http/answer", json={"query": "Ai?"}).status_code == 503


def test_prebuilt_row_is_read_only(pg_setup):
    service, _, _, _, _ = pg_setup
    service.repository.create(KnowledgeBaseRecord(kb_id="pg_prebuilt", kind="prebuilt", status="READY"))
    assert service.get("pg_prebuilt")["managed"] is False
    with pytest.raises(KBConflictError):
        service.create("pg_prebuilt")
    with pytest.raises(KBConflictError):
        service.upload("pg_prebuilt", [("note.txt", BytesIO(b"Synthetic note"))])
    with pytest.raises(KBConflictError):
        service.build("pg_prebuilt")


def test_interrupted_build_with_complete_artifact_recovers_ready(pg_setup):
    service, _, _, _, _ = pg_setup
    service.create("pg_resume")
    service.upload("pg_resume", [("note.md", BytesIO(b"# Synthetic meeting\nA valid decision."))])
    assert service.build("pg_resume")["status"] == "READY"
    assert service.repository.transition("pg_resume", ("READY",), "BUILDING")
    assert service.reconcile_startup()["recovered"] == 1
    assert service.get("pg_resume")["status"] == "READY"
    service.require_ready("pg_resume")
