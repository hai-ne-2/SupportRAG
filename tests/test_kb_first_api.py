"""Kiểm tra startup KB-first bằng KB và LLM giả, không gọi API ngoài."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from test_knowledge_base_api import setup_kbs
from test_knowledge_base_answer_api import FakeLLM
from test_kb_management_api import FakeKBRepository
from support_rag.api import create_app
from support_rag.core.config import ROOT
from support_rag.services import resources
from support_rag.services.answer import KnowledgeBaseAnswerService
from support_rag.services.kb_management import KnowledgeBaseManagementService
from support_rag.services.resources import KnowledgeBaseNotFoundError, KnowledgeBaseServiceManager
from support_rag.ingestion.knowledge_base import load_knowledge_base
from support_rag.core.io import sha256_file
from support_rag.storage.kb_repository import document_record
from support_rag.storage.models import KnowledgeBaseRecord


def test_kb_first_startup_search_and_citation(setup_kbs, monkeypatch):
    root, cache, encoder, reranker, loads, loader = setup_kbs
    monkeypatch.setenv("SUPPORTRAG_KB_ID", "alpha")
    monkeypatch.setattr(resources, "load_corpus", lambda *_: pytest.fail("Không đọc CSConDa."))
    manager = KnowledgeBaseServiceManager(kb_root=root, loader=loader)
    kb = load_knowledge_base("alpha", root)
    record = KnowledgeBaseRecord(kb_id="alpha", kind="prebuilt", status="READY",
                                 manifest_sha256=sha256_file(root / "alpha/manifest.json"))
    record.documents = [document_record("alpha", name=row["source_path"],
                                        size_bytes=row["size_bytes"], sha256=row["sha256"],
                                        artifact_document_id=row["document_id"])
                        for row in kb.documents]
    repository = FakeKBRepository()
    repository.create(record)
    management = KnowledgeBaseManagementService(root, root.parent / "uploads", cache,
                                                 repository=repository, retrieval_manager=manager)
    llm = FakeLLM()

    def make_manager(legacy):
        assert legacy is None
        return manager

    app = create_app(
        kb_manager_factory=make_manager,
        kb_management_factory=lambda _: management,
        kb_answer_factory=lambda current, _: KnowledgeBaseAnswerService(
            current, llm, allow_external_context=True,
        ),
    )
    with TestClient(app) as client:
        assert client.get("/health").json() == {
            "status": "ready", "kb_id": "alpha", "chunks": 3,
            "methods": ["bm25", "dense", "hybrid", "reranker"],
        }
        assert loads == {"e5": 1, "reranker": 1}
        assert client.post("/search", json={"query": "Hỏi"}).status_code == 503
        assert client.post("/answer", json={"query": "Hỏi"}).status_code == 503
        for method in ("hybrid", "reranker"):
            response = client.post(
                "/knowledge-bases/alpha/search",
                json={"query": "Ai đề xuất?", "method": method, "top_k": 2},
            )
            assert response.status_code == 200
            assert len(response.json()["results"]) == 2
        response = client.post(
            "/knowledge-bases/alpha/answer",
            json={"query": "Ai đề xuất?", "method": "reranker", "top_k": 2},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["citations"][0]["chunk_id"] in body["prompt_chunk_ids"]
        assert body["citations"][0]["source_path"] in ("hop/01.pdf", "02.md")
        assert len(llm.calls) == 1
        assert loads == {"e5": 1, "reranker": 1}
        assert all(len(texts) == 1 and texts[0].startswith("query: ") for texts, _ in encoder.calls)
        assert reranker.pairs
    assert manager._services == {}
    assert app.state.default_kb_id is None


def test_kb_first_startup_reports_missing_kb(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPPORTRAG_KB_ID", "absent")
    manager = KnowledgeBaseServiceManager(kb_root=tmp_path)
    with pytest.raises(KnowledgeBaseNotFoundError):
        with TestClient(create_app(kb_manager_factory=lambda _: manager)):
            pass
    assert manager._services == {}


def test_kb_first_startup_reports_missing_model(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPPORTRAG_KB_ID", "alpha")
    (tmp_path / "alpha").mkdir()

    def missing_model(*args, **kwargs):
        raise FileNotFoundError("Thiếu checkpoint local.")

    manager = KnowledgeBaseServiceManager(kb_root=tmp_path, loader=missing_model)
    with pytest.raises(FileNotFoundError, match="checkpoint"):
        with TestClient(create_app(kb_manager_factory=lambda _: manager)):
            pass
    assert manager._services == {}


def test_kb_root_relative_to_project(monkeypatch):
    monkeypatch.setenv("SUPPORTRAG_KB_ROOT", "data/runtime/knowledge_bases")
    manager = resources.create_kb_manager(None)
    assert manager.kb_root == (ROOT / "data/runtime/knowledge_bases").resolve()
