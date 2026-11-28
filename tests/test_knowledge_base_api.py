"""API KB dùng fixture synthetic và model giả; không gọi mạng hay CSConDa reader."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from test_knowledge_base_embeddings import FakeEncoder, MODEL
from test_knowledge_base_reader import make_kb, refresh_manifest
from test_online_api import make_service
from support_rag.api import create_app
from support_rag.core.io import write_json_atomic, write_jsonl_atomic
from support_rag.ingestion.artifacts import read_jsonl_objects
from support_rag.services import resources
from support_rag.services.resources import KnowledgeBaseServiceManager


class FakeReranker:
    def __init__(self) -> None:
        self.tokenizer = self
        self.pairs: list[tuple[str, str]] = []

    def __call__(self, queries, documents, **kwargs):
        return {"length": [len(q.split()) + len(d.split()) for q, d in zip(queries, documents)]}

    def predict(self, pairs, **kwargs):
        self.pairs = list(pairs)
        return np.arange(len(pairs), dtype=np.float32)


@pytest.fixture
def setup_kbs(tmp_path, monkeypatch):
    root, cache = tmp_path / "kbs", tmp_path / "cache"
    for kb_id in ("alpha", "beta", "gamma"):
        directory = make_kb(root, kb_id)
        if kb_id == "beta":
            # Nội dung riêng giúp phát hiện API lấy nhầm corpus dù fixture dùng cùng chunk IDs.
            documents = list(read_jsonl_objects(directory / "documents.jsonl"))
            chunks = list(read_jsonl_objects(directory / "chunks.jsonl"))
            corpus = list(read_jsonl_objects(directory / "corpus.jsonl"))
            text = "# Ghi chú\nAn: Thông tin chỉ có trong beta.\n"
            documents[1]["text_units"][0]["text"] = text
            documents[1]["size_bytes"] = len(text.encode())
            documents[1]["sha256"] = hashlib.sha256(text.encode()).hexdigest()
            chunks[2]["text"] = corpus[2]["text"] = text
            chunks[2]["char_end"] = len(text)
            chunks[2]["token_count"] = len(text.split()) + 3
            for name, rows in (("documents", documents), ("chunks", chunks), ("corpus", corpus)):
                write_jsonl_atomic(directory / f"{name}.jsonl", rows)
            manifest_path = directory / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            fingerprint = [[doc["source_path"], doc["sha256"]] for doc in documents]
            manifest["input_fingerprint"] = hashlib.sha256(
                json.dumps(fingerprint, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            write_json_atomic(manifest_path, manifest)
            refresh_manifest(directory)
        resources.cache_knowledge_base_embeddings(
            kb_id, FakeEncoder, MODEL, kb_root=root, cache_root=cache,
        )
    encoder = FakeEncoder()
    reranker = FakeReranker()
    loads = {"e5": 0, "reranker": 0}
    monkeypatch.setattr(resources, "_local_e5_metadata", lambda *args: MODEL)

    def load_e5(*args):
        loads["e5"] += 1
        return encoder

    def load_reranker(*args, **kwargs):
        loads["reranker"] += 1
        return reranker

    def forbid(*args, **kwargs):
        pytest.fail("HTTP search không được encode lại corpus hoặc ghi cache.")

    monkeypatch.setattr(resources, "_load_local_e5", load_e5)
    monkeypatch.setattr(resources, "validate_local_checkpoint", lambda *args: {})
    monkeypatch.setattr(resources, "load_cross_encoder", load_reranker)
    monkeypatch.setattr(resources.EmbeddingCache, "save", forbid)

    def loader(kb_id, **kwargs):
        return resources.load_knowledge_base_service(kb_id, cache_root=cache, **kwargs)

    return root, cache, encoder, reranker, loads, loader


def test_http_search_serialization_isolation_and_legacy_api(setup_kbs):
    root, _, encoder, reranker, loads, loader = setup_kbs
    manager = KnowledgeBaseServiceManager(kb_root=root, loader=loader)
    legacy, *_ = make_service()
    with TestClient(create_app(lambda: legacy, lambda _: None, lambda _: manager)) as client:
        assert client.get("/health").json() == {
            "status": "ready", "documents": 20, "modes": ["fast", "quality"],
        }
        assert client.post("/search", json={"query": "Tìm thử", "top_k": 1}).status_code == 200
        assert client.post("/answer", json={"query": "Tìm thử"}).status_code == 503
        for kb_id in ("alpha", "beta"):
            response = client.post(
                f"/knowledge-bases/{kb_id}/search",
                json={"query": "phê duyệt", "method": "hybrid", "top_k": 2},
            )
            assert response.status_code == 200
            body = response.json()
            assert body["kb_id"] == kb_id and body["method"] == "hybrid"
            assert body["score_type"] == "rrf" and body["candidate_count"] == 3
            assert len(body["results"]) == 2
            assert [hit["rank"] for hit in body["results"]] == [1, 2]
            for hit in body["results"]:
                assert hit["chunk_id"].startswith("chunk-")
                assert hit["document_id"] in ("doc-pdf", "doc-md")
                assert hit["source_path"] in ("hop/01.pdf", "02.md")
                assert set(hit) == {
                    "chunk_id", "text", "score", "rank", "document_id", "source_path",
                    "page_numbers", "page_start", "page_end", "chunk_index",
                }
            assert body["total_time_ms"] >= 0
        assert loads == {"e5": 1, "reranker": 0}
        beta_only = client.post(
            "/knowledge-bases/beta/search",
            json={"query": "beta", "method": "bm25", "top_k": 1},
        ).json()["results"][0]
        alpha_only = client.post(
            "/knowledge-bases/alpha/search",
            json={"query": "beta", "method": "bm25", "top_k": 1},
        ).json()["results"][0]
        assert "chỉ có trong beta" in beta_only["text"]
        assert "chỉ có trong beta" not in alpha_only["text"]
        assert all(len(texts) == 1 and texts[0].startswith("query: ") for texts, _ in encoder.calls)
        assert len(encoder.calls) == 2
        quality = client.post(
            "/knowledge-bases/alpha/search",
            json={"query": "phê duyệt", "method": "reranker", "top_k": 1},
        )
        assert quality.status_code == 200
        assert quality.json()["score_type"] == "cross_encoder_logit"
        assert quality.json()["candidate_count"] == len(reranker.pairs) == 3
        assert loads == {"e5": 1, "reranker": 1}
        repeat = client.post(
            "/knowledge-bases/alpha/search",
            json={"query": "phê duyệt", "method": "dense", "top_k": 10},
        )
        assert repeat.status_code == 200 and len(repeat.json()["results"]) == 3
        assert repeat.json()["score_type"] == "cosine"
        assert loads == {"e5": 1, "reranker": 1}
        assert manager._services["alpha"].reranker is reranker
        assert set(manager._services) == {"alpha", "beta"}
        assert client.post(
            "/knowledge-bases/gamma/search", json={"query": "Hỏi", "method": "bm25"},
        ).status_code == 200
        assert set(manager._services) == {"alpha", "gamma"}
        assert loads == {"e5": 1, "reranker": 1}
    assert not manager._services and manager._encoder is None and manager._reranker is None


def test_bm25_only_never_loads_model_or_cache(setup_kbs):
    root, _, encoder, _, loads, loader = setup_kbs
    manager = KnowledgeBaseServiceManager(kb_root=root, loader=loader)
    legacy, *_ = make_service()
    with TestClient(create_app(lambda: legacy, lambda _: None, lambda _: manager)) as client:
        response = client.post(
            "/knowledge-bases/alpha/search",
            json={"query": "chưa phê duyệt", "method": "bm25", "top_k": 1},
        )
        assert response.status_code == 200
        assert response.json()["score_type"] == "bm25"
        assert response.json()["results"][0]["page_numbers"] in ([1], [2], [])
        assert loads == {"e5": 0, "reranker": 0} and encoder.calls == []


def test_default_lifecycle_shares_existing_models_without_loading_kb():
    legacy, *_ = make_service()
    application = create_app(lambda: legacy, lambda _: None)
    with TestClient(application) as client:
        manager = application.state.kb_manager
        assert manager._encoder is legacy.encoder
        assert manager._reranker is legacy.reranker
        assert manager._services == {}
        assert client.get("/health").status_code == 200
    assert application.state.kb_manager is None


@pytest.mark.parametrize("payload", [
    {"query": "   "}, {"query": "x", "method": "unknown"},
    {"query": "x", "top_k": 0}, {"query": "x", "top_k": 11},
    {"method": "bm25"},
])
def test_kb_api_rejects_invalid_body(setup_kbs, payload):
    root, _, _, _, _, loader = setup_kbs
    legacy, *_ = make_service()
    with TestClient(create_app(lambda: legacy, lambda _: None,
                               lambda _: KnowledgeBaseServiceManager(kb_root=root, loader=loader))) as client:
        assert client.post("/knowledge-bases/alpha/search", json=payload).status_code == 422


def test_kb_api_error_mapping_hides_internal_paths(setup_kbs, monkeypatch):
    root, _, _, _, _, loader = setup_kbs
    legacy, *_ = make_service()
    with TestClient(create_app(lambda: legacy, lambda _: None,
                               lambda _: KnowledgeBaseServiceManager(kb_root=root, loader=loader))) as client:
        assert client.post("/knowledge-bases/absent/search", json={"query": "x"}).status_code == 404
        assert client.post("/knowledge-bases/ALPHA/search", json={"query": "x"}).status_code == 422
        def cache_missing(*args, **kwargs):
            raise FileNotFoundError("/private/cache/embeddings.npy")
        monkeypatch.setattr(resources.EmbeddingCache, "load", cache_missing)
        missing = client.post("/knowledge-bases/alpha/search", json={"query": "x"})
        assert missing.status_code == 503
        assert missing.json() == {"detail": "Knowledge Base retrieval is unavailable."}
        assert "/private" not in missing.text


@pytest.mark.parametrize("error", [FileNotFoundError("/private/model.safetensors"),
                                    ValueError("/private/cache/metadata.json")])
def test_kb_api_model_or_cache_failure_returns_sanitized_503(setup_kbs, monkeypatch, error):
    root, _, _, _, _, loader = setup_kbs
    legacy, *_ = make_service()
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(resources, "_local_e5_metadata", fail)
    with TestClient(create_app(lambda: legacy, lambda _: None,
                               lambda _: KnowledgeBaseServiceManager(kb_root=root, loader=loader))) as client:
        response = client.post("/knowledge-bases/alpha/search", json={"query": "x", "method": "dense"})
        assert response.status_code == 503
        assert response.json() == {"detail": "Knowledge Base retrieval is unavailable."}
        assert "/private" not in response.text


def test_kb_api_response_json_round_trip(setup_kbs):
    root, _, _, _, _, loader = setup_kbs
    legacy, *_ = make_service()
    with TestClient(create_app(lambda: legacy, lambda _: None,
                               lambda _: KnowledgeBaseServiceManager(kb_root=root, loader=loader))) as client:
        response = client.post("/knowledge-bases/alpha/search", json={"query": "phê duyệt", "method": "bm25"})
        data = json.loads(response.text)
        assert response.status_code == 200 and data["kb_id"] == "alpha"
        assert len(data["results"]) == 3
        assert any(hit["page_numbers"] == [2] for hit in data["results"])

