"""Online API tests use fake retrieval models and synthetic documents."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pytest
from fastapi.testclient import TestClient
from uvicorn.importer import import_from_string

from support_rag.api import app, create_app
from support_rag.api.app import app as module_app
from support_rag.api.app import create_app as module_create_app
from support_rag.services.retrieval import OnlineRetrievalService
from support_rag.retrieval.bm25 import Document, RetrievalHit


def test_api_package_keeps_public_imports_and_uvicorn_target() -> None:
    assert app is module_app is import_from_string("support_rag.api:app")
    assert create_app is module_create_app


def hits(ids: Sequence[str]) -> list[RetrievalHit]:
    return [RetrievalHit(doc_id, 1.0, rank) for rank, doc_id in enumerate(ids, 1)]


class FakeBM25:
    def __init__(self, ids: list[str]) -> None:
        self.ids = ids
        self.calls = 0

    def search(self, query: str, top_k: int) -> list[RetrievalHit]:
        self.calls += 1
        assert top_k == 10
        return hits(self.ids)


class FakeDense:
    def __init__(self, ids: list[str]) -> None:
        self.ids = ids
        self.calls = 0

    def search_batch(self, query_ids, query_embeddings, *, top_k, query_batch_size):
        self.calls += 1
        assert query_ids == ["online-query"] and top_k == 10 and query_batch_size == 1
        assert query_embeddings.shape == (1, 2)
        return {"online-query": hits(self.ids)}


class FakeEncoder:
    def __init__(self) -> None:
        self.inputs: list[list[str]] = []

    def encode(self, inputs, **kwargs):
        self.inputs.append(list(inputs))
        return np.asarray([[1.0, 0.0]], dtype=np.float32)


class FakeTokenizer:
    def __call__(self, queries, documents, **kwargs):
        return {"length": [len(query.split()) + len(doc.split()) + 3 for query, doc in zip(queries, documents, strict=True)]}


class FakeReranker:
    tokenizer = FakeTokenizer()

    def __init__(self) -> None:
        self.pairs: list[tuple[str, str]] = []

    def predict(self, pairs, **kwargs):
        self.pairs = list(pairs)
        return np.asarray([int(doc.split("-")[-1]) for _, doc in pairs], dtype=np.float32)


def make_service(dense_start: int = 10) -> tuple[OnlineRetrievalService, FakeBM25, FakeDense, FakeEncoder, FakeReranker]:
    documents = tuple(Document(f"doc-{index:02d}", f"passage-{index:02d}") for index in range(20))
    bm25 = FakeBM25([f"doc-{index:02d}" for index in range(10)])
    dense = FakeDense([f"doc-{index:02d}" for index in range(dense_start, dense_start + 10)])
    encoder = FakeEncoder()
    reranker = FakeReranker()
    service = OnlineRetrievalService(documents, bm25, dense, encoder, reranker)
    return service, bm25, dense, encoder, reranker


def test_fast_mode_uses_rrf_without_reranker() -> None:
    service, bm25, dense, encoder, reranker = make_service()
    result = service.search("Tôi muốn hoàn tiền", "fast", 3)
    assert result.mode == "fast" and result.score_type == "rrf"
    assert result.candidate_count == 10 and result.truncated_pairs == 0
    assert [hit.doc_id for hit in result.results] == ["doc-00", "doc-10", "doc-01"]
    assert [hit.rank for hit in result.results] == [1, 2, 3]
    assert result.results[0].score == pytest.approx(1 / 61)
    assert bm25.calls == dense.calls == 1 and reranker.pairs == []
    assert encoder.inputs == [["query: Tôi muốn hoàn tiền"]]
    assert result.timings_ms["reranking"] == 0


def test_quality_scores_full_union_before_top_k() -> None:
    service, _, _, encoder, reranker = make_service()
    result = service.search("Cần hỗ trợ", "quality", 3)
    assert result.score_type == "cross_encoder_logit"
    assert result.candidate_count == 20
    assert len(reranker.pairs) == 20
    assert all(query == "Cần hỗ trợ" for query, _ in reranker.pairs)
    assert [hit.doc_id for hit in result.results] == ["doc-19", "doc-18", "doc-17"]
    assert [hit.score for hit in result.results] == [19.0, 18.0, 17.0]
    assert [hit.rank for hit in result.results] == [1, 2, 3]
    assert encoder.inputs == [["query: Cần hỗ trợ"]]
    assert result.timings_ms["reranking"] > 0


def test_quality_deduplicates_overlapping_candidates() -> None:
    service, _, _, _, reranker = make_service(dense_start=5)
    result = service.search("Tra cứu đơn hàng", "quality", 10)
    assert result.candidate_count == 15
    assert len(reranker.pairs) == 15
    assert len({hit.doc_id for hit in result.results}) == 10
    assert all(hit.doc_id in service.corpus for hit in result.results)


def test_api_lifecycle_and_response_schema() -> None:
    service, _, _, _, _ = make_service()
    loads = []

    def loader():
        loads.append(True)
        return service

    with TestClient(create_app(loader)) as client:
        assert client.get("/health").json() == {
            "status": "ready", "documents": 20, "modes": ["fast", "quality"]
        }
        for mode in ("fast", "quality"):
            response = client.post("/search", json={"query": "Xin chào", "mode": mode, "top_k": 2})
            assert response.status_code == 200
            body = response.json()
            assert body["query"] == "Xin chào" and body["mode"] == mode
            assert len(body["results"]) == 2
            assert set(body["results"][0]) == {"rank", "doc_id", "text", "score"}
            assert all(key in body["timings_ms"] for key in (
                "bm25", "dense_query_encoding", "dense_search", "candidate_fusion", "reranking", "total"
            ))
    assert len(loads) == 1


@pytest.mark.parametrize("payload", [
    {"query": "   "},
    {"query": "x", "mode": "invalid"},
    {"query": "x", "top_k": 0},
    {"query": "x", "top_k": 11},
    {"mode": "fast"},
])
def test_api_rejects_invalid_requests(payload) -> None:
    with TestClient(create_app(lambda: make_service()[0])) as client:
        assert client.post("/search", json=payload).status_code == 422


def test_api_maps_retrieval_error_to_503() -> None:
    service, _, dense, _, _ = make_service()
    dense.ids[0] = "missing-document"
    with TestClient(create_app(lambda: service)) as client:
        response = client.post("/search", json={"query": "Tìm đơn", "mode": "fast"})
        assert response.status_code == 503
        assert response.json()["detail"] == "Retrieval is temporarily unavailable."


def test_service_rejects_invalid_direct_calls() -> None:
    service, *_ = make_service()
    with pytest.raises(ValueError, match="Query"):
        service.search("   ")
    with pytest.raises(ValueError, match="top_k"):
        service.search("x", top_k=11)
    with pytest.raises(ValueError, match="Mode"):
        service.search("x", mode="unexpected")  # type: ignore[arg-type]
