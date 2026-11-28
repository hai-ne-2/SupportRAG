"""Tính Retrieval metrics bằng ID; không suy qrels từ thứ tự dòng."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence, Set
from typing import Any

from support_rag.evaluation.retrieval.inputs import (
    PRIMARY_COMPLEX, PRIMARY_SIMPLE, SECONDARY_GENERAL, Query,
)


def _validate_metric_inputs(
    retrieved_doc_ids: Sequence[str], relevant_doc_ids: Set[str], k: int
) -> None:
    if k <= 0:
        raise ValueError("k must be positive.")
    if not relevant_doc_ids:
        raise ValueError("At least one relevant document is required.")
    if len(retrieved_doc_ids) != len(set(retrieved_doc_ids)):
        raise ValueError("Retrieved document IDs must be unique.")


def recall_at_k(
    retrieved_doc_ids: Sequence[str], relevant_doc_ids: Set[str], k: int
) -> float:
    """Tính tỷ lệ document liên quan xuất hiện trong Top-K."""
    _validate_metric_inputs(retrieved_doc_ids, relevant_doc_ids, k)
    retrieved = set(retrieved_doc_ids[:k])
    return len(retrieved & relevant_doc_ids) / len(relevant_doc_ids)


def reciprocal_rank_at_k(
    retrieved_doc_ids: Sequence[str], relevant_doc_ids: Set[str], k: int
) -> float:
    """Tính nghịch đảo hạng của document liên quan đầu tiên trong Top-K."""
    _validate_metric_inputs(retrieved_doc_ids, relevant_doc_ids, k)
    for rank, doc_id in enumerate(retrieved_doc_ids[:k], start=1):
        if doc_id in relevant_doc_ids:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    retrieved_doc_ids: Sequence[str], relevant_doc_ids: Set[str], k: int
) -> float:
    """Tính nDCG nhị phân tại K."""
    _validate_metric_inputs(retrieved_doc_ids, relevant_doc_ids, k)
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, doc_id in enumerate(retrieved_doc_ids[:k], start=1)
        if doc_id in relevant_doc_ids
    )
    ideal_relevant = min(len(relevant_doc_ids), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_relevant + 1))
    return dcg / idcg


def evaluate_rankings(
    rankings: Mapping[str, Sequence[str]],
    qrels: Mapping[str, Set[str]],
) -> dict[str, float | int]:
    """Tính metrics trên toàn bộ queries, kể cả retrieval misses."""
    if not rankings:
        raise ValueError("At least one query ranking is required.")

    missing_qrels = sorted(set(rankings) - set(qrels))
    if missing_qrels:
        raise ValueError(f"Missing qrels for query IDs: {missing_qrels[:10]}")

    metric_rows: list[tuple[float, float, float, float, float]] = []
    for query_id, retrieved_doc_ids in rankings.items():
        relevant_doc_ids = qrels[query_id]
        metric_rows.append(
            (
                recall_at_k(retrieved_doc_ids, relevant_doc_ids, 1),
                recall_at_k(retrieved_doc_ids, relevant_doc_ids, 5),
                recall_at_k(retrieved_doc_ids, relevant_doc_ids, 10),
                reciprocal_rank_at_k(retrieved_doc_ids, relevant_doc_ids, 10),
                ndcg_at_k(retrieved_doc_ids, relevant_doc_ids, 10),
            )
        )

    query_count = len(metric_rows)
    columns = list(zip(*metric_rows, strict=True))
    return {
        "query_count": query_count,
        "Recall@1": sum(columns[0]) / query_count,
        "Recall@5": sum(columns[1]) / query_count,
        "Recall@10": sum(columns[2]) / query_count,
        "MRR@10": sum(columns[3]) / query_count,
        "nDCG@10": sum(columns[4]) / query_count,
    }


GROUP_ORDER = (
    "Primary Overall",
    PRIMARY_SIMPLE,
    PRIMARY_COMPLEX,
    SECONDARY_GENERAL,
)
METRIC_NAMES = ("Recall@1", "Recall@5", "Recall@10", "MRR@10", "nDCG@10")


def evaluate_grouped_rankings(
    queries: Sequence[Query],
    rankings: Mapping[str, Sequence[str]],
    qrels: Mapping[str, set[str]],
) -> dict[str, Any]:
    """Dùng lại M2 metrics cho từng nhóm Development query."""
    query_ids = {query.query_id for query in queries}
    if set(rankings) != query_ids or set(qrels) != query_ids:
        raise ValueError("Rankings, qrels and queries must contain identical IDs.")

    query_groups = {
        "Primary Overall": [
            query for query in queries if query.query_type != SECONDARY_GENERAL
        ],
        PRIMARY_SIMPLE: [
            query for query in queries if query.query_type == PRIMARY_SIMPLE
        ],
        PRIMARY_COMPLEX: [
            query for query in queries if query.query_type == PRIMARY_COMPLEX
        ],
        SECONDARY_GENERAL: [
            query for query in queries if query.query_type == SECONDARY_GENERAL
        ],
    }
    groups: dict[str, Any] = {}
    for group_name in GROUP_ORDER:
        group_queries = query_groups[group_name]
        if not group_queries:
            continue
        group_ids = [query.query_id for query in group_queries]
        group_rankings = {query_id: rankings[query_id] for query_id in group_ids}
        group_qrels = {query_id: qrels[query_id] for query_id in group_ids}
        values = evaluate_rankings(group_rankings, group_qrels)
        values["failures_at_10"] = sum(
            not (set(group_rankings[query_id][:10]) & group_qrels[query_id])
            for query_id in group_ids
        )
        groups[group_name] = values
    return {
        "groups": groups,
        "metric_definitions": {
            "Recall@k": "relevant documents retrieved in top-k / relevant documents",
            "MRR@10": "mean reciprocal rank of first relevant document within top 10",
            "nDCG@10": "mean binary normalized discounted cumulative gain at 10",
        },
    }


