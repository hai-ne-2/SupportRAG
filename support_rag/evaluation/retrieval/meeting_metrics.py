"""Metrics graded cho bộ câu hỏi Meeting Full; giữ nguyên metrics nhị phân M2–M5."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from support_rag.evaluation.retrieval.metrics import recall_at_k, reciprocal_rank_at_k


def graded_ndcg_at_k(ranked_ids: Sequence[str], grades: Mapping[str, int], k: int) -> float:
    """Grade 1/2 dùng gain 2^grade-1; ranking thiếu hit nhận điểm 0."""
    if k <= 0 or not grades or len(ranked_ids) != len(set(ranked_ids)):
        raise ValueError("k, qrels hoặc ranking không hợp lệ.")
    if any(type(grade) is not int or grade not in (1, 2) for grade in grades.values()):
        raise ValueError("Relevance grade phải là 1 hoặc 2.")

    def dcg(values: Sequence[int]) -> float:
        return sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(values, 1))

    observed = [grades.get(doc_id, 0) for doc_id in ranked_ids[:k]]
    ideal = sorted(grades.values(), reverse=True)[:k]
    return dcg(observed) / dcg(ideal)


def evidence_coverage_at_k(
    ranked_ids: Sequence[str], evidence_groups: Sequence[Mapping[str, Any]], k: int,
) -> tuple[float, bool]:
    """Một nhóm đạt khi có ít nhất một chunk thay thế; full cần đủ mọi nhóm."""
    if k <= 0 or not evidence_groups or len(ranked_ids) != len(set(ranked_ids)):
        raise ValueError("k, evidence groups hoặc ranking không hợp lệ.")
    retrieved = set(ranked_ids[:k])
    covered = 0
    for group in evidence_groups:
        alternatives = group.get("alternative_chunk_ids")
        if not isinstance(alternatives, list) or not alternatives:
            raise ValueError("Evidence group thiếu alternative_chunk_ids.")
        covered += bool(retrieved.intersection(alternatives))
    return covered / len(evidence_groups), covered == len(evidence_groups)


def score_meeting_query(case: Mapping[str, Any], ranked_ids: Sequence[str]) -> dict[str, float | bool]:
    """Dùng qrels sau khi đã có ranking, không đưa nhãn vào service Retrieval."""
    if not case["answerable"]:
        raise ValueError("Unanswerable không có mẫu số Retrieval.")
    direct = {doc_id for doc_id, grade in case["relevance"].items() if grade == 2}
    if not direct:
        raise ValueError("Query không có chunk grade 2.")
    values: dict[str, float | bool] = {
        f"Recall@{k}": recall_at_k(ranked_ids, direct, k) for k in (1, 3, 5)
    }
    values["MRR@5"] = reciprocal_rank_at_k(ranked_ids, direct, 5)
    values["nDCG@5"] = graded_ndcg_at_k(ranked_ids, case["relevance"], 5)
    if case["category"] == "multi_hop":
        coverage, full = evidence_coverage_at_k(ranked_ids, case["evidence_groups"], 5)
        values["Evidence Coverage@5"] = coverage
        values["Full Evidence Coverage@5"] = full
    return values


def summarize_meeting_method(
    cases: Sequence[Mapping[str, Any]], rows: Sequence[Mapping[str, Any]],
    corpus_ids: set[str],
) -> dict[str, Any]:
    """Tính trên mọi answerable query; missing ranking vẫn nhận điểm 0."""
    expected = {case["query_id"]: case for case in cases if case["answerable"]}
    if not expected or len(expected) != sum(case["answerable"] for case in cases):
        raise ValueError("Query IDs trùng hoặc không có answerable query.")
    row_by_id = {row["query_id"]: row for row in rows}
    if len(row_by_id) != len(rows) or not set(row_by_id) <= set(expected):
        raise ValueError("Per-query results có query ID lặp hoặc không thuộc fixture.")
    scored: dict[str, dict[str, float | bool]] = {}
    latencies: list[float] = []
    for query_id, case in expected.items():
        row = row_by_id.get(query_id)
        ranking = [] if row is None else row["ranked_ids"]
        if len(ranking) != len(set(ranking)) or not set(ranking) <= corpus_ids:
            raise ValueError(f"Ranking có chunk ID lặp/ngoài corpus: {query_id}")
        scored[query_id] = score_meeting_query(case, ranking)
        if row is not None:
            latency = row.get("retrieval_time_ms")
            if not isinstance(latency, (int, float)) or not math.isfinite(latency) or latency < 0:
                raise ValueError(f"Latency không hợp lệ: {query_id}")
            latencies.append(float(latency))

    def aggregate(query_ids: list[str]) -> dict[str, float | int]:
        names = ("Recall@1", "Recall@3", "Recall@5", "MRR@5", "nDCG@5")
        result: dict[str, float | int] = {"queries": len(query_ids)}
        result.update({name: sum(float(scored[q][name]) for q in query_ids) / len(query_ids) for name in names})
        if all(expected[q]["category"] == "multi_hop" for q in query_ids):
            result["Evidence Coverage@5"] = sum(float(scored[q]["Evidence Coverage@5"]) for q in query_ids) / len(query_ids)
            result["Full Evidence Coverage@5"] = sum(bool(scored[q]["Full Evidence Coverage@5"]) for q in query_ids) / len(query_ids)
        return result

    categories = sorted({case["category"] for case in expected.values()})
    return {
        "overall": aggregate(list(expected)),
        "by_category": {
            category: aggregate([q for q, case in expected.items() if case["category"] == category])
            for category in categories
        },
        "retrieval_latency_ms": {
            "completed": len(latencies), "p50": float(np.percentile(latencies, 50)) if latencies else None,
            "p95": float(np.percentile(latencies, 95)) if latencies else None,
        },
        "missing_results": len(expected) - len(rows),
    }
