"""Tests for ID-based retrieval metrics."""

from __future__ import annotations

import math

import pytest

from support_rag.evaluation.retrieval.metrics import (
    evaluate_rankings,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank_at_k,
)


def test_recall_at_k() -> None:
    retrieved = ["d1", "d2", "d3"]
    relevant = {"d2", "d4"}

    assert recall_at_k(retrieved, relevant, 1) == 0.0
    assert recall_at_k(retrieved, relevant, 2) == 0.5
    assert recall_at_k(retrieved, relevant, 10) == 0.5


def test_reciprocal_rank_at_k() -> None:
    assert reciprocal_rank_at_k(["d1", "d2", "d3"], {"d2"}, 10) == 0.5
    assert reciprocal_rank_at_k(["d1", "d2", "d3"], {"missing"}, 10) == 0.0


def test_ndcg_at_k() -> None:
    assert ndcg_at_k(["d1", "d2"], {"d1"}, 10) == 1.0
    assert ndcg_at_k(["d1", "d2"], {"d2"}, 10) == pytest.approx(
        1.0 / math.log2(3)
    )
    assert ndcg_at_k(["d1", "d2"], {"missing"}, 10) == 0.0


def test_aggregate_metrics_include_failed_queries() -> None:
    metrics = evaluate_rankings(
        {"q1": ["d1", "d2"], "q2": ["d1", "d2"]},
        {"q1": {"d1"}, "q2": {"missing"}},
    )

    assert metrics["query_count"] == 2
    assert metrics["Recall@1"] == 0.5
    assert metrics["Recall@10"] == 0.5
    assert metrics["MRR@10"] == 0.5
    assert metrics["nDCG@10"] == 0.5


def test_missing_qrels_raise_instead_of_identity_fallback() -> None:
    with pytest.raises(ValueError, match="Missing qrels"):
        evaluate_rankings({"q1": ["d1"]}, {})
