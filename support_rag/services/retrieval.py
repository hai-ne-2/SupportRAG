"""Điều phối BM25, Dense, RRF và reranker cho truy vấn online."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from support_rag.core.models import Document, RetrievalHit, SearchHit, SearchMode, SearchOutput
from support_rag.ingestion.knowledge_base import KnowledgeBase
from support_rag.retrieval.dense import QUERY_PREFIX, encode_prefixed_texts
from support_rag.retrieval.fusion import RankedHit, reciprocal_rank_fusion
from support_rag.retrieval.reranker import candidate_union, rerank_candidates


KB_METHODS = ("bm25", "dense", "hybrid", "reranker")


@dataclass(frozen=True)
class KnowledgeBaseHit:
    """Một chunk được xếp hạng kèm metadata nguồn nguyên vẹn để dùng cho citation."""

    chunk_id: str
    text: str
    score: float
    rank: int
    document_id: str
    source_path: str
    page_numbers: tuple[int, ...]
    page_start: int | None
    page_end: int | None
    chunk_index: int


@dataclass(frozen=True)
class KnowledgeBaseSearchOutput:
    kb_id: str
    query: str
    method: str
    results: tuple[KnowledgeBaseHit, ...]
    score_type: str
    candidate_count: int
    truncated_pairs: int
    total_time_ms: float


class KnowledgeBaseRetrievalService:
    """Điều phối các thuật toán có sẵn trên một KB; không đọc qrels/ground truth."""

    def __init__(self, kb: KnowledgeBase, bm25: Any, dense: Any = None,
                 encoder: Any = None, reranker: Any = None) -> None:
        self.kb_id = kb.kb_id
        self.corpus = {doc.doc_id: doc.text for doc in kb.corpus}
        self.chunks = {chunk["chunk_id"]: chunk for chunk in kb.chunks}
        if not self.corpus or set(self.chunks) != set(self.corpus):
            raise ValueError("KB corpus/chunks không khớp hoặc rỗng.")
        if dense is not None and tuple(dense.doc_ids) != tuple(doc.doc_id for doc in kb.corpus):
            raise ValueError("Dense document IDs không khớp thứ tự corpus KB.")
        self.bm25, self.dense, self.encoder, self.reranker = bm25, dense, encoder, reranker
        self._inference_lock = threading.Lock()

    def _attach_sources(self, hits: list[RetrievalHit]) -> tuple[KnowledgeBaseHit, ...]:
        """Tra metadata bằng ID, không suy luận nguồn theo thứ tự ranking."""
        results = []
        for hit in hits:
            if hit.doc_id not in self.corpus:
                raise ValueError("Retriever trả chunk nằm ngoài KB được chọn.")
            chunk = self.chunks[hit.doc_id]
            results.append(KnowledgeBaseHit(
                chunk_id=hit.doc_id, text=self.corpus[hit.doc_id], score=hit.score, rank=hit.rank,
                document_id=chunk["document_id"], source_path=chunk["source_path"],
                page_numbers=tuple(chunk["page_numbers"]), page_start=chunk["page_start"],
                page_end=chunk["page_end"], chunk_index=chunk["chunk_index"],
            ))
        return tuple(results)

    def search(self, query: str, method: str = "hybrid", top_k: int = 5) -> KnowledgeBaseSearchOutput:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query phải có nội dung không rỗng.")
        if method not in KB_METHODS:
            raise ValueError(f"method phải thuộc {KB_METHODS}.")
        if type(top_k) is not int or not 1 <= top_k <= 10:
            raise ValueError("top_k phải là số nguyên trong 1..10.")
        if method != "bm25" and (self.dense is None or self.encoder is None):
            raise ValueError("Service chưa nạp Dense; chọn method phù hợp lúc khởi tạo.")
        if method == "reranker" and self.reranker is None:
            raise ValueError("Service chưa nạp Cross-Encoder.")
        started = time.perf_counter()
        depth = min(10, len(self.corpus))
        limit = min(top_k, len(self.corpus))
        truncated = 0
        with self._inference_lock:
            bm25_hits = self.bm25.search(query, top_k=depth) if method != "dense" else []
            dense_hits = []
            if method != "bm25":
                vector = encode_prefixed_texts(
                    self.encoder, [query], prefix=QUERY_PREFIX, batch_size=1, show_progress_bar=False,
                )
                dense_hits = self.dense.search_batch(
                    ["kb-query"], vector, top_k=depth, query_batch_size=1,
                )["kb-query"]
            if method in ("bm25", "dense"):
                selected = bm25_hits if method == "bm25" else dense_hits
                candidate_count = len(selected)
                hits = selected[:limit]
                score_type = "bm25" if method == "bm25" else "cosine"
            else:
                bm25_ranked = tuple(RankedHit(hit.doc_id, hit.rank) for hit in bm25_hits)
                dense_ranked = tuple(RankedHit(hit.doc_id, hit.rank) for hit in dense_hits)
                # Giữ toàn bộ union cho reranking; Top-K chỉ cắt sau bước cuối.
                fused = reciprocal_rank_fusion(
                    {"bm25": bm25_ranked, "dense": dense_ranked}, rrf_k=60,
                    corpus_doc_ids=set(self.corpus),
                )
                candidate_count = len(fused)
                if method == "hybrid":
                    hits = [RetrievalHit(h.doc_id, h.fusion_score, h.final_rank) for h in fused[:limit]]
                    score_type = "rrf"
                else:
                    candidates = candidate_union(
                        bm25_ranked, dense_ranked, self.corpus,
                        {h.doc_id: h.final_rank for h in fused}, expected_count=depth,
                    )
                    ranked, truncated = rerank_candidates(
                        self.reranker, query, candidates, batch_size=8, max_length=512, top_k=limit,
                    )
                    hits = [RetrievalHit(h["doc_id"], h["reranker_score"], h["final_rank"]) for h in ranked]
                    score_type = "cross_encoder_logit"
            results = self._attach_sources(hits)
        return KnowledgeBaseSearchOutput(
            self.kb_id, query, method, results, score_type, candidate_count, truncated,
            (time.perf_counter() - started) * 1000,
        )


class OnlineRetrievalService:
    """Giữ model và corpus trong bộ nhớ để phục vụ nhiều request CPU."""

    def __init__(
        self,
        documents: tuple[Document, ...],
        bm25: Any,
        dense: Any,
        encoder: Any,
        reranker: Any,
        *,
        dense_batch_size: int = 8,
        reranker_batch_size: int = 8,
        reranker_max_length: int = 512,
    ) -> None:
        corpus = {document.doc_id: document.text for document in documents}
        if len(corpus) != len(documents) or len(corpus) < 10:
            raise ValueError("Online corpus must contain at least 10 unique documents.")
        if dense_batch_size <= 0 or reranker_batch_size <= 0 or not 1 <= reranker_max_length <= 512:
            raise ValueError("Invalid online inference configuration.")
        self.corpus = corpus
        self.corpus_doc_ids = set(corpus)
        self.bm25 = bm25
        self.dense = dense
        self.encoder = encoder
        self.reranker = reranker
        self.dense_batch_size = dense_batch_size
        self.reranker_batch_size = reranker_batch_size
        self.reranker_max_length = reranker_max_length
        self._inference_lock = threading.Lock()

    @property
    def document_count(self) -> int:
        return len(self.corpus)

    def search(self, query: str, mode: SearchMode = "fast", top_k: int = 10) -> SearchOutput:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must contain non-whitespace text.")
        if mode not in ("fast", "quality"):
            raise ValueError("Mode must be fast or quality.")
        if not 1 <= top_k <= 10:
            raise ValueError("top_k must be in 1..10.")

        request_started = time.perf_counter()
        # Tuần tự hóa inference vì các request chia sẻ model CPU đã load.
        with self._inference_lock:
            started = time.perf_counter()
            bm25_hits = self.bm25.search(query, top_k=10)
            bm25_ms = (time.perf_counter() - started) * 1000

            started = time.perf_counter()
            query_embedding = encode_prefixed_texts(
                self.encoder,
                [query],
                prefix=QUERY_PREFIX,
                batch_size=self.dense_batch_size,
                show_progress_bar=False,
            )
            dense_encode_ms = (time.perf_counter() - started) * 1000

            started = time.perf_counter()
            dense_hits = self.dense.search_batch(
                ["online-query"], query_embedding, top_k=10, query_batch_size=1
            )["online-query"]
            dense_search_ms = (time.perf_counter() - started) * 1000
            if len(bm25_hits) != 10 or len(dense_hits) != 10:
                raise RuntimeError("Both retrievers must return Top-10 documents.")

            bm25_ranked = tuple(RankedHit(hit.doc_id, hit.rank) for hit in bm25_hits)
            dense_ranked = tuple(RankedHit(hit.doc_id, hit.rank) for hit in dense_hits)
            started = time.perf_counter()
            hybrid = reciprocal_rank_fusion(
                {"bm25": bm25_ranked, "dense": dense_ranked},
                rrf_k=60,
                top_k=10,
                corpus_doc_ids=self.corpus_doc_ids,
            )
            if mode == "quality":
                candidates = candidate_union(
                    bm25_ranked,
                    dense_ranked,
                    self.corpus,
                    {hit.doc_id: hit.final_rank for hit in hybrid},
                )
            fusion_ms = (time.perf_counter() - started) * 1000

            reranking_ms = 0.0
            truncated_pairs = 0
            if mode == "quality":
                started = time.perf_counter()
                ranked, truncated_pairs = rerank_candidates(
                    self.reranker,
                    query,
                    candidates,
                    batch_size=self.reranker_batch_size,
                    max_length=self.reranker_max_length,
                    top_k=top_k,
                )
                reranking_ms = (time.perf_counter() - started) * 1000
                results = tuple(
                    SearchHit(
                        rank=hit["final_rank"],
                        doc_id=hit["doc_id"],
                        text=self.corpus[hit["doc_id"]],
                        score=hit["reranker_score"],
                    )
                    for hit in ranked
                )
                candidate_count = len(candidates)
                score_type = "cross_encoder_logit"
            else:
                results = tuple(
                    SearchHit(
                        rank=hit.final_rank,
                        doc_id=hit.doc_id,
                        text=self.corpus[hit.doc_id],
                        score=hit.fusion_score,
                    )
                    for hit in hybrid[:top_k]
                )
                candidate_count = len(hybrid)
                score_type = "rrf"

        timings_ms = {
            "bm25": bm25_ms,
            "dense_query_encoding": dense_encode_ms,
            "dense_search": dense_search_ms,
            "candidate_fusion": fusion_ms,
            "reranking": reranking_ms,
            "total": (time.perf_counter() - request_started) * 1000,
        }
        return SearchOutput(
            query=query,
            mode=mode,
            results=results,
            score_type=score_type,
            candidate_count=candidate_count,
            truncated_pairs=truncated_pairs,
            timings_ms=timings_ms,
        )
