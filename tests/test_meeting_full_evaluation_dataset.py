"""Kiểm tra fixture đánh giá bằng dữ liệu synthetic, không chạy inference."""

from __future__ import annotations

import json
import hashlib
from collections import Counter
from copy import deepcopy
from pathlib import Path

import pytest

from support_rag.evaluation.answer.meeting_dataset import direct_qrels, load_meeting_cases, validate_meeting_cases
from support_rag.evaluation.answer.full_run import FullMeetingRunStore
from support_rag.evaluation.answer.manual_review import summarize_manual_full
from support_rag.evaluation.retrieval.metrics import recall_at_k, reciprocal_rank_at_k
from scripts.experiments.reaggregate_meeting_v1 import reaggregate


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data/datasets/meeting_full"
CASES = DATASET / "evaluation/cases.jsonl"
CHUNKS = ROOT / "data/runtime/knowledge_bases/meeting_full/chunks.jsonl"
V1_CASES = DATASET / "evaluation/cases_v1_145.jsonl"
V1_MANIFEST = DATASET / "evaluation/manifest_v1_145.json"


def _fixture() -> tuple[list[dict], list[dict]]:
    cases, _ = load_meeting_cases(CASES)
    chunks = [json.loads(line) for line in CHUNKS.read_text(encoding="utf-8").splitlines()]
    return cases, chunks


def test_meeting_full_fixture_has_valid_evidence() -> None:
    cases, chunks = _fixture()
    validate_meeting_cases(cases, chunks, DATASET / "documents")
    assert len(chunks) == 228
    assert len({chunk["source_path"] for chunk in chunks}) == 30
    assert sum(case["answerable"] for case in cases) == 130
    assert len({case["query_id"] for case in cases}) == 150


def test_meeting_full_fixture_sha256_is_stable() -> None:
    _, digest = load_meeting_cases(CASES)
    assert digest == "6e98f2919f09477897059e5801e49f20ca91a261f2f9e487db9275deaa55f2b6"


def test_qrels_adapter_excludes_unanswerable_and_uses_direct_evidence() -> None:
    cases, _ = _fixture()
    qrels = direct_qrels(cases)
    assert len(qrels) == 130
    assert all(qrels.values())
    first = cases[0]
    assert qrels[first["query_id"]] == {
        cid for cid, grade in first["relevance"].items() if grade == 2
    }
    ranking = list(qrels[first["query_id"]])
    assert recall_at_k(ranking, qrels[first["query_id"]], 3) == 1.0
    assert reciprocal_rank_at_k(ranking, qrels[first["query_id"]], 5) == 1.0


def test_questions_are_outside_corpus_and_old_smoke_questions_are_excluded() -> None:
    cases, chunks = _fixture()
    assert CASES.parent != DATASET / "documents"
    assert not any("reference_answer" in chunk["text"] or "mf-001" in chunk["text"] for chunk in chunks)
    old_smoke_questions = {
        "Ai đề xuất PostgreSQL?",
        "Ai đề xuất PgBouncer?",
        "PgBouncer được phê duyệt vào ngày nào?",
        "Nhóm đã quyết định triển khai Redis chưa?",
    }
    assert not old_smoke_questions & {case["question"] for case in cases}


def test_missing_chunk_label_is_rejected() -> None:
    cases, chunks = _fixture()
    broken = deepcopy(cases)
    cid = broken[0]["relevant_chunk_ids"].pop()
    broken[0]["relevance"].pop(cid)
    with pytest.raises(ValueError):
        validate_meeting_cases(broken, chunks, DATASET / "documents")


def test_mismatched_quote_is_rejected() -> None:
    cases, chunks = _fixture()
    broken = deepcopy(cases)
    broken[0]["evidence_quotes"][0]["quote"] = "câu không có trong transcript"
    with pytest.raises(ValueError, match="Quote"):
        validate_meeting_cases(broken, chunks, DATASET / "documents")


def test_multi_hop_needs_two_sources() -> None:
    cases, chunks = _fixture()
    broken = deepcopy(cases)
    case = next(case for case in broken if case["category"] == "multi_hop")
    case["evidence_groups"][1]["alternative_chunk_ids"] = case["evidence_groups"][0]["alternative_chunk_ids"]
    with pytest.raises(ValueError, match="Multi-hop"):
        validate_meeting_cases(broken, chunks, DATASET / "documents")


def test_group_needs_own_quote() -> None:
    cases, chunks = _fixture()
    broken = deepcopy(cases)
    case = next(case for case in broken if case["category"] == "multi_hop")
    case["evidence_quotes"] = [
        item for item in case["evidence_quotes"] if item.get("fact_id") != "f2"
    ]
    with pytest.raises(ValueError, match="Evidence group chưa có quote"):
        validate_meeting_cases(broken, chunks, DATASET / "documents")


def test_unanswerable_has_no_retrieval_label() -> None:
    cases, chunks = _fixture()
    broken = deepcopy(cases)
    case = next(case for case in broken if case["category"] == "unanswerable")
    case["relevance"] = {chunks[0]["chunk_id"]: 2}
    case["relevant_chunk_ids"] = [chunks[0]["chunk_id"]]
    with pytest.raises(ValueError, match="Unanswerable"):
        validate_meeting_cases(broken, chunks, DATASET / "documents")


def test_v1_cohort_preserves_historical_cases_and_labels() -> None:
    original, chunks = _fixture()
    selected, digest = load_meeting_cases(V1_CASES)
    manifest = json.loads(V1_MANIFEST.read_text(encoding="utf-8"))
    assert digest == manifest["cases_sha256"]
    assert [case for case in original if case["query_id"] in {item["query_id"] for item in selected}] == selected
    assert len(selected) == 145 and sum(case["answerable"] for case in selected) == 127
    assert Counter(case["category"] for case in selected) == manifest["category_counts"]
    cohort_path = ROOT / "data/experiments/results/meeting_full_answer_full/full_v3_groq20b/cohorts/quality_145_v1/manifest.json"
    cohort = json.loads(cohort_path.read_text(encoding="utf-8"))
    assert hashlib.sha256(cohort_path.read_bytes()).hexdigest() == manifest["historical_cohort_manifest_sha256"]
    assert [case["query_id"] for case in selected] == cohort["cohort"]["query_ids"]
    validate_meeting_cases(selected, chunks, DATASET / "documents",
                           expected_categories=manifest["category_counts"],
                           expected_count=145, expected_answerable=127)


def test_v1_metrics_reproduce_from_saved_rankings() -> None:
    result = reaggregate(V1_CASES, V1_MANIFEST,
                         ROOT / "data/experiments/results/meeting_full_retrieval",
                         ROOT / "data/runtime/knowledge_bases", DATASET / "documents")
    saved = json.loads((ROOT / "data/experiments/results/meeting_full_retrieval_v1_145/metrics.json").read_text())
    assert result == saved
    assert all(value["overall"]["queries"] == 127 and value["missing_results"] == 0
               for value in result.values())


def test_v1_reaggregation_rejects_changed_saved_grade(tmp_path: Path) -> None:
    original = ROOT / "data/experiments/results/meeting_full_retrieval"
    (tmp_path / "metadata.json").write_bytes((original / "metadata.json").read_bytes())
    lines = (original / "per_query.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["hits"][0]["grade"] = 0 if row["hits"][0]["grade"] else 2
    lines[0] = json.dumps(row, ensure_ascii=False)
    (tmp_path / "per_query.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Hit không khớp"):
        reaggregate(V1_CASES, V1_MANIFEST, tmp_path,
                    ROOT / "data/runtime/knowledge_bases", DATASET / "documents")


def test_v1_answer_quality_reproduces_approved_judgments() -> None:
    cases, _ = load_meeting_cases(V1_CASES)
    run_dir = ROOT / "data/experiments/results/meeting_full_answer_full/full_v3_groq20b"
    store = FullMeetingRunStore(run_dir, json.loads((run_dir / "manifest.json").read_text()))
    summary = summarize_manual_full(cases, store)
    for method, correctness, faithfulness, citation in (
        ("hybrid", 148 / 254, 216 / 262, 202 / 262),
        ("reranker", 161 / 254, 231 / 270, 224 / 270),
    ):
        row = summary[method]["overall"]
        assert row["planned"] == row["approved"] == 145
        assert row["answerable"] == 127 and row["execution_errors"] == 0
        assert row["answer_correctness"] == pytest.approx(correctness)
        assert row["faithfulness"] == pytest.approx(faithfulness)
        assert row["citation_support"] == pytest.approx(citation)
