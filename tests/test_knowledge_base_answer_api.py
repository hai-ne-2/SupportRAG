"""Kiểm tra KB Answer API bằng KB/LLM giả, không gọi Gemini thật."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from test_knowledge_base_api import setup_kbs
from test_online_api import make_service
from support_rag.api import create_app
from support_rag.generation.grounding import (
    INSUFFICIENT_ANSWER, NORMALIZED_EMPTY_REFUSAL_ANSWER,
    GenerationResult, LLMRateLimited, LLMTimeout, LLMUnavailable,
)
from support_rag.services.answer import AnswerService, KnowledgeBaseAnswerService
from support_rag.services.resources import KnowledgeBaseNotFoundError, KnowledgeBaseServiceManager
from support_rag.services.retrieval import KnowledgeBaseHit, KnowledgeBaseSearchOutput


def hit(kb_id: str, text: str, *, rank: int = 1, page: int | None = 2) -> KnowledgeBaseHit:
    digest = hashlib.sha256(f"{kb_id}:{rank}:{text}".encode()).hexdigest()
    return KnowledgeBaseHit(
        chunk_id=f"kb-{kb_id}-chunk-{digest}", text=text, score=0.8, rank=rank,
        document_id=f"kb-{kb_id}-doc-{digest}", source_path=f"guides/{kb_id}.pdf",
        page_numbers=(page,) if page else (), page_start=page, page_end=page,
        chunk_index=rank - 1,
    )


class FakeManager:
    def __init__(self, *, text: str = "Nam đề xuất thử PgBouncer.") -> None:
        self.text = text
        self.calls: list[tuple[str, str, str, int]] = []
        self.closed = False
        self.error: Exception | None = None
        self.empty = False
        self.many = False
        self.wrong_kb = False

    def search(self, kb_id: str, query: str, method: str, top_k: int) -> KnowledgeBaseSearchOutput:
        self.calls.append((kb_id, query, method, top_k))
        if self.error:
            raise self.error
        chosen = "other" if self.wrong_kb else kb_id
        results = () if self.empty else tuple(
            hit(chosen, self.text, rank=rank)
            for rank in range(1, 11 if self.many else 2)
        )
        score_type = {"bm25": "bm25", "dense": "cosine", "hybrid": "rrf", "reranker": "cross_encoder_logit"}[method]
        return KnowledgeBaseSearchOutput(chosen, query, method, results, score_type, len(results), 0, 1.25)

    def close(self) -> None:
        self.closed = True


class FakeLLM:
    model_name = "fake-gemini"

    def __init__(self, responder: Callable[[dict], dict] | Exception | None = None) -> None:
        self.responder = responder
        self.calls: list[tuple[str, dict]] = []
        self.closes = 0

    def generate(self, system: str, user: str) -> GenerationResult:
        payload = json.loads(user)
        self.calls.append((system, payload))
        if isinstance(self.responder, Exception):
            raise self.responder
        response = (self.responder or self._default_response)(payload)
        return GenerationResult(json.dumps(response, ensure_ascii=False), 210, 54, 0)

    @staticmethod
    def _default_response(payload: dict) -> dict:
        return {
            "answer": "Nam đề xuất thử PgBouncer.",
            "sources": [payload["documents"][0]["doc_id"]],
            "insufficient_context": False,
        }

    def close(self) -> None:
        self.closes += 1


def make_app(manager: FakeManager, llm: FakeLLM, *, allow: bool = True):
    legacy, *_ = make_service()
    old_answer = AnswerService(legacy, llm, allow_external_context=False)
    class FakeManagement:
        def require_ready(self, kb_id):
            return None

        def close(self):
            return None

    return create_app(
        lambda: legacy, lambda _: old_answer, lambda _: manager,  # type: ignore[arg-type]
        lambda kb_manager, _: KnowledgeBaseAnswerService(kb_manager, llm, allow_external_context=allow),
        lambda _: FakeManagement(),
    )


def test_kb_answer_contains_source_metadata_and_prompt_context():
    manager, llm = FakeManager(), FakeLLM()
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={
            "query": "Ai đề xuất PgBouncer?", "method": "hybrid", "top_k": 3,
        })
        assert response.status_code == 200
        body = response.json()
        assert body["kb_id"] == "alpha" and body["method"] == "hybrid"
        assert body["answer"] == "Nam đề xuất thử PgBouncer."
        assert body["model_name"] == "fake-gemini"
        assert (body["input_tokens"], body["output_tokens"], body["thought_tokens"]) == (210, 54, 0)
        assert body["retrieval_time_ms"] >= 0 and body["generation_time_ms"] >= 0
        assert body["total_time_ms"] >= body["generation_time_ms"]
        source = body["citations"][0]
        retrieved = body["retrieved_chunks"][0]
        assert source["citation_id"] == source["chunk_id"] == retrieved["chunk_id"]
        assert source["chunk_id"] == body["prompt_chunk_ids"][0]
        assert source["document_id"] == retrieved["document_id"]
        assert source["source_path"] == "guides/alpha.pdf"
        assert source["page_numbers"] == [2] and source["page_start"] == source["page_end"] == 2
        assert source["text"] == retrieved["text"] == manager.text
        assert body["insufficient_information"] is False and not body["context_truncated"]
        system, payload = llm.calls[0]
        assert "mâu thuẫn" in system and "dữ liệu không đáng tin cậy" in system
        assert "Không suy diễn ngày hiệu lực" in system
        assert set(payload) == {"question", "documents"}
        prompt_doc = payload["documents"][0]
        assert prompt_doc["doc_id"] == source["chunk_id"]
        assert prompt_doc["text"] == manager.text
        assert prompt_doc["document_id"] == source["document_id"]
        assert prompt_doc["source_path"] == source["source_path"]
        assert prompt_doc["page_numbers"] == [2]
        assert manager.calls == [("alpha", "Ai đề xuất PgBouncer?", "hybrid", 3)]
        assert client.get("/health").status_code == 200
        assert client.post("/search", json={"query": "Tìm thử", "top_k": 1}).status_code == 200
        assert client.post("/answer", json={"query": "Tìm thử"}).status_code == 403
        assert client.post("/knowledge-bases/alpha/search", json={"query": "x"}).status_code == 200
    assert manager.closed and llm.closes == 1


def test_two_kbs_have_distinct_prompt_and_citations():
    manager, llm = FakeManager(), FakeLLM()
    with TestClient(make_app(manager, llm)) as client:
        a = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"}).json()
        b = client.post("/knowledge-bases/beta/answer", json={"query": "Hỏi"}).json()
        assert a["citations"][0]["chunk_id"] != b["citations"][0]["chunk_id"]
        assert a["citations"][0]["source_path"] == "guides/alpha.pdf"
        assert b["citations"][0]["source_path"] == "guides/beta.pdf"
        assert llm.calls[0][1]["documents"][0]["doc_id"] == a["prompt_chunk_ids"][0]
        assert llm.calls[1][1]["documents"][0]["doc_id"] == b["prompt_chunk_ids"][0]


@pytest.mark.parametrize("responder", [
    lambda p: {"answer": "Sai nguồn", "sources": ["kb-other-chunk-" + "f" * 64], "insufficient_context": False},
    lambda p: {"answer": "Xem kb-other-chunk-" + "f" * 64, "sources": [p["documents"][0]["doc_id"]], "insufficient_context": False},
])
def test_unknown_citation_or_id_in_answer_is_rejected(responder):
    manager, llm = FakeManager(), FakeLLM(responder)
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"})
        assert response.status_code == 502
        assert "unknown" in response.json()["detail"]


@pytest.mark.parametrize("answer,insufficient,sources,expected_code", [
    (None, True, [], "GEN_ANSWER_TYPE_INVALID"),
    ("  ", False, [], "GEN_ANSWER_EMPTY"),
    ("  ", True, ["unknown-id"], "GEN_ANSWER_EMPTY"),
    ("PRIVATE_MODEL_CONTENT", "true", [], "GEN_CONTEXT_FLAG_INVALID"),
    ("PRIVATE_MODEL_CONTENT", False, ["unknown-id"], "GEN_CITATION_INVALID"),
])
def test_validation_code_is_logged_and_returned_without_model_content(
    caplog, answer, insufficient, sources, expected_code,
):
    manager = FakeManager(text="PRIVATE_DOCUMENT_CONTENT")
    llm = FakeLLM(lambda p: {
        "answer": answer, "sources": sources, "insufficient_context": insufficient,
    })
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "PRIVATE_QUERY"})
    assert response.status_code == 502
    assert response.headers["X-Generation-Error-Code"] == expected_code
    assert expected_code in caplog.text
    for private in ("PRIVATE_DOCUMENT_CONTENT", "PRIVATE_MODEL_CONTENT", "PRIVATE_QUERY"):
        assert private not in caplog.text


def test_abstention_and_empty_context_do_not_invent_sources():
    manager = FakeManager()
    llm = FakeLLM(lambda p: {"answer": "Không rõ", "sources": [], "insufficient_context": True})
    with TestClient(make_app(manager, llm)) as client:
        body = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"}).json()
        assert body["answer"] == INSUFFICIENT_ANSWER
        assert body["citations"] == [] and body["insufficient_information"] is True
        manager.empty = True
        body = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"}).json()
        assert body["answer"] == INSUFFICIENT_ANSWER
        assert body["retrieved_chunks"] == body["prompt_chunk_ids"] == body["citations"] == []
        assert len(llm.calls) == 1


def test_kb_answer_normalizes_empty_explicit_refusal_without_citations():
    manager = FakeManager()
    llm = FakeLLM(lambda _: {"answer": " \n ", "sources": [], "insufficient_context": True})
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "Không có bằng chứng?"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == NORMALIZED_EMPTY_REFUSAL_ANSWER
    assert body["insufficient_information"] is True
    assert body["citations"] == []
    assert len(body["prompt_chunk_ids"]) == 1  # Đã có context nhưng model chọn từ chối.


def test_prompt_budget_reports_truncated_chunks():
    manager, llm = FakeManager(text="Đoạn rất dài. " * 1200), FakeLLM()
    with TestClient(make_app(manager, llm)) as client:
        body = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"}).json()
        assert body["context_truncated"] is True
        assert body["truncated_chunk_ids"] == body["prompt_chunk_ids"]
        assert len(json.dumps(llm.calls[0][1], ensure_ascii=False).encode()) <= 8192
        assert len(body["retrieved_chunks"][0]["text"]) > len(llm.calls[0][1]["documents"][0]["text"])
        assert body["citations"][0]["text"] == llm.calls[0][1]["documents"][0]["text"]


def test_citation_to_retrieved_but_omitted_chunk_is_rejected():
    text = "Thông tin nhiều điều kiện. " * 1000
    manager = FakeManager(text=text)
    manager.many = True
    omitted_id = hit("alpha", text, rank=10).chunk_id
    llm = FakeLLM(lambda p: {
        "answer": "Trả lời giả lập", "sources": [omitted_id], "insufficient_context": False,
    })
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi", "top_k": 10})
        assert response.status_code == 502
        assert omitted_id not in {doc["doc_id"] for doc in llm.calls[0][1]["documents"]}


@pytest.mark.parametrize("payload", [
    {"query": "   "}, {"query": "x", "method": "unknown"},
    {"query": "x", "top_k": 0}, {"query": "x", "top_k": 11},
    {"query": "a" * 1001}, {"method": "bm25"},
])
def test_kb_answer_request_validation(payload):
    manager, llm = FakeManager(), FakeLLM()
    with TestClient(make_app(manager, llm)) as client:
        assert client.post("/knowledge-bases/alpha/answer", json=payload).status_code == 422
        assert manager.calls == [] and llm.calls == []


def test_missing_key_or_opt_in_blocks_before_retrieval(monkeypatch):
    manager, llm = FakeManager(), FakeLLM()
    legacy, *_ = make_service()
    with TestClient(create_app(lambda: legacy, lambda _: None, lambda _: manager)) as client:  # type: ignore[arg-type]
        assert client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"}).status_code == 503
    assert manager.calls == []
    monkeypatch.setenv("SUPPORTRAG_ALLOW_KB_TO_GROQ", "0")
    old = AnswerService(legacy, llm, allow_external_context=False)
    with TestClient(create_app(lambda: legacy, lambda _: old, lambda _: manager)) as client:  # type: ignore[arg-type]
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"})
        assert response.status_code == 403
        assert client.post("/answer", json={"query": "Hỏi"}).status_code == 403
    assert manager.calls == [] and llm.calls == []


@pytest.mark.parametrize("error,status", [
    (KnowledgeBaseNotFoundError("/private/kb"), 404),
    (FileNotFoundError("/private/cache/embeddings.npy"), 503),
    (ValueError("/private/cache/metadata.json"), 503),
    (LLMTimeout("timeout"), 504),
    (LLMUnavailable("offline"), 503),
    (LLMRateLimited("quota"), 429),
])
def test_kb_answer_maps_errors_without_internal_paths(error, status):
    manager, llm = FakeManager(), FakeLLM()
    if isinstance(error, (KnowledgeBaseNotFoundError, FileNotFoundError, ValueError)):
        manager.error = error
    else:
        llm.responder = error
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"})
        assert response.status_code == status
        assert "/private" not in response.text


def test_cross_kb_retrieval_mismatch_fails_before_generation():
    manager, llm = FakeManager(), FakeLLM()
    manager.wrong_kb = True
    with TestClient(make_app(manager, llm)) as client:
        response = client.post("/knowledge-bases/alpha/answer", json={"query": "Hỏi"})
        assert response.status_code == 503
        assert llm.calls == []


def test_real_manager_fake_models_reuses_cache_for_answer(setup_kbs):
    root, _, encoder, reranker, loads, loader = setup_kbs
    manager = KnowledgeBaseServiceManager(kb_root=root, loader=loader)
    legacy, *_ = make_service()
    llm = FakeLLM()
    old = AnswerService(legacy, llm, allow_external_context=False)
    with TestClient(create_app(
        lambda: legacy, lambda _: old, lambda _: manager,
        lambda kb_manager, _: KnowledgeBaseAnswerService(kb_manager, llm, allow_external_context=True),
    )) as client:
        for method in ("bm25", "dense", "hybrid", "reranker"):
            response = client.post("/knowledge-bases/alpha/answer", json={
                "query": "Ai phê duyệt?", "method": method, "top_k": 2,
            })
            assert response.status_code == 200
            body = response.json()
            assert body["method"] == method and len(body["retrieved_chunks"]) == 2
            assert set(c["chunk_id"] for c in body["citations"]).issubset(body["prompt_chunk_ids"])
        assert loads == {"e5": 1, "reranker": 1}
        assert len(encoder.calls) == 3
        assert all(len(texts) == 1 and texts[0].startswith("query: ") for texts, _ in encoder.calls)
        assert len(reranker.pairs) == 3
    assert llm.closes == 1

