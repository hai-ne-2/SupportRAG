"""Metrics Meeting Full dùng qrels giả; không load checkpoint hoặc gọi mạng."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from support_rag.core.io import write_json_atomic, write_jsonl_atomic
from support_rag.evaluation.retrieval.meeting_benchmark import METHODS, run_meeting_retrieval
from support_rag.evaluation.retrieval.meeting_metrics import (
    evidence_coverage_at_k, graded_ndcg_at_k, score_meeting_query,
    summarize_meeting_method,
)
from support_rag.evaluation.retrieval.metrics import recall_at_k, reciprocal_rank_at_k


def case(query_id: str = "q1", category: str = "multi_hop") -> dict:
    return {
        "query_id": query_id, "question": "Câu hỏi giả?", "category": category,
        "answerable": True, "relevance": {"a": 2, "b": 1, "c": 2},
        "evidence_groups": [
            {"fact_id": "f1", "alternative_chunk_ids": ["a"]},
            {"fact_id": "f2", "alternative_chunk_ids": ["c"]},
        ],
    }


def test_graded_ndcg_uses_grade_one_and_keeps_binary_metric_untouched() -> None:
    grades = {"a": 2, "b": 1}
    assert graded_ndcg_at_k(["a", "b"], grades, 5) == 1.0
    expected = (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))
    assert graded_ndcg_at_k(["b", "a"], grades, 5) == pytest.approx(expected)
    assert graded_ndcg_at_k([], grades, 5) == 0.0
    with pytest.raises(ValueError):
        graded_ndcg_at_k(["a", "a"], grades, 5)


def test_recall_mrr_and_evidence_coverage_use_direct_chunks_only() -> None:
    item = case()
    scores = score_meeting_query(item, ["b", "a"])
    assert scores["Recall@1"] == 0.0
    assert scores["Recall@3"] == 0.5
    assert scores["Recall@5"] == 0.5
    assert scores["MRR@5"] == 0.5
    assert scores["Evidence Coverage@5"] == 0.5
    assert scores["Full Evidence Coverage@5"] is False
    assert evidence_coverage_at_k(["a", "c"], item["evidence_groups"], 5) == (1.0, True)
    assert score_meeting_query(item, ["x"])["MRR@5"] == 0.0


def test_meeting_metrics_keep_shared_binary_formula() -> None:
    item = case()
    ranking = ["b", "a", "x"]
    direct = {chunk_id for chunk_id, grade in item["relevance"].items() if grade == 2}
    scores = score_meeting_query(item, ranking)
    assert scores["Recall@1"] == recall_at_k(ranking, direct, 1) == 0.0
    assert scores["Recall@3"] == recall_at_k(ranking, direct, 3) == 0.5
    assert scores["MRR@5"] == reciprocal_rank_at_k(ranking, direct, 5) == 0.5


def test_missing_result_stays_in_denominator_and_latency_uses_completed_only() -> None:
    cases = [case(), case("q2", "single_fact")]
    rows = [{"query_id": "q1", "ranked_ids": ["a", "c"], "retrieval_time_ms": 2.0}]
    summary = summarize_meeting_method(cases, rows, {"a", "b", "c"})
    assert summary["overall"]["queries"] == 2
    assert summary["overall"]["Recall@5"] == 0.5
    assert summary["missing_results"] == 1
    assert summary["retrieval_latency_ms"] == {"completed": 1, "p50": 2.0, "p95": 2.0}
    assert summary["by_category"]["multi_hop"]["Full Evidence Coverage@5"] == 1.0
    with pytest.raises(ValueError, match="ngoài corpus"):
        summarize_meeting_method(cases, [{"query_id": "q1", "ranked_ids": ["alien"],
                                        "retrieval_time_ms": 1.0}], {"a", "b", "c"})


class FakeService:
    kb_id = "meeting_full"
    corpus = {"a": "a", "b": "b", "c": "c"}

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int]] = []

    def search(self, question: str, method: str, top_k: int) -> SimpleNamespace:
        self.calls.append((question, method, top_k))
        ids = ["b", "a", "c"] if method == "bm25" else ["a", "c", "b"]
        hits = [SimpleNamespace(chunk_id=doc_id, score=float(3-rank), rank=rank,
                                document_id="doc", source_path="synthetic.md")
                for rank, doc_id in enumerate(ids, 1)]
        return SimpleNamespace(kb_id=self.kb_id, query=question, method=method,
                               results=hits, total_time_ms=1.0,
                               candidate_count=3, truncated_pairs=0,
                               score_type=method)


def test_fake_benchmark_calls_each_method_and_is_reproducible(tmp_path: Path) -> None:
    cases = [case()]
    first = FakeService()
    first_metrics, first_rows = run_meeting_retrieval(cases, first, set(first.corpus))
    second = FakeService()
    second_metrics, second_rows = run_meeting_retrieval(cases, second, set(second.corpus))
    assert first.calls == [("Câu hỏi giả?", method, 5) for method in METHODS]
    assert (first_metrics, first_rows) == (second_metrics, second_rows)
    assert first_metrics["bm25"]["overall"]["MRR@5"] == 0.5
    assert first_metrics["reranker"]["overall"]["Recall@5"] == 1.0
    write_json_atomic(tmp_path / "metrics.json", first_metrics)
    write_jsonl_atomic(tmp_path / "per_query.jsonl", first_rows)
    assert json.loads((tmp_path / "metrics.json").read_text()) == first_metrics
    assert len((tmp_path / "per_query.jsonl").read_text().splitlines()) == 4
