"""Chạy cùng bộ câu hỏi trên bốn method của KB service hiện có."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from support_rag.evaluation.retrieval.meeting_metrics import summarize_meeting_method


METHODS = ("bm25", "dense", "hybrid", "reranker")


def run_meeting_retrieval(
    cases: Sequence[Mapping[str, Any]], service: Any, corpus_ids: set[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Qrels chỉ được đọc sau search; service luôn nhận question, method và Top-5."""
    answerable = [case for case in cases if case["answerable"]]
    if not answerable or len({case["query_id"] for case in answerable}) != len(answerable):
        raise ValueError("Không có query hoặc query IDs bị trùng.")
    if not corpus_ids or set(service.corpus) != corpus_ids:
        raise ValueError("Corpus IDs không khớp service.")
    details: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    for method in METHODS:
        completed: list[dict[str, Any]] = []
        for case in answerable:
            query_id = case["query_id"]
            try:
                result = service.search(case["question"], method, 5)
                if result.kb_id != service.kb_id or result.method != method or result.query != case["question"]:
                    raise ValueError("Search response không khớp request.")
                hits = list(result.results)
                ranked_ids = [hit.chunk_id for hit in hits]
                if len(hits) > 5 or len(ranked_ids) != len(set(ranked_ids)) or not set(ranked_ids) <= corpus_ids:
                    raise ValueError("Ranking Top-5 có ID không hợp lệ.")
                if any(hit.rank != rank or not math.isfinite(hit.score) for rank, hit in enumerate(hits, 1)):
                    raise ValueError("Rank hoặc score không hợp lệ.")
                if not math.isfinite(result.total_time_ms) or result.total_time_ms < 0:
                    raise ValueError("Latency không hợp lệ.")
                completed.append({"query_id": query_id, "ranked_ids": ranked_ids,
                                  "retrieval_time_ms": result.total_time_ms})
                details.append({
                    "query_id": query_id, "category": case["category"], "method": method,
                    "question": case["question"], "retrieval_time_ms": result.total_time_ms,
                    "candidate_count": result.candidate_count,
                    "truncated_pairs": result.truncated_pairs,
                    "score_type": result.score_type,
                    "hits": [{
                        "chunk_id": hit.chunk_id, "score": hit.score, "rank": hit.rank,
                        "document_id": hit.document_id, "source_path": hit.source_path,
                        "grade": case["relevance"].get(hit.chunk_id, 0),
                    } for hit in hits], "error": None,
                })
            except (OSError, RuntimeError, ValueError) as error:
                # Lỗi của một query vẫn ở mẫu số; lưu lỗi để phân biệt với miss hợp lệ.
                details.append({
                    "query_id": query_id, "category": case["category"], "method": method,
                    "question": case["question"], "retrieval_time_ms": None,
                    "candidate_count": None, "truncated_pairs": None,
                    "score_type": None, "hits": [],
                    "error": f"{type(error).__name__}: {error}",
                })
        metrics[method] = summarize_meeting_method(answerable, completed, corpus_ids)
    return metrics, details
