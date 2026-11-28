"""Cohort 145 câu: chọn đủ hai method, khóa nguồn và giữ phiếu chấm trống."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from support_rag.core.io import sha256_file
from support_rag.evaluation.answer.full_run import FullMeetingRunStore
from support_rag.evaluation.answer.quality_cohort import (
    COHORT_ID, EXCLUDED_QUERY_IDS, build_quality_cohort,
)


def _case(number: int) -> dict:
    if number <= 40:
        category = "single_fact"
    elif number <= 70:
        category = "paraphrased"
    elif number <= 95:
        category = "multi_hop"
    elif number <= 115:
        category = "temporal"
    elif number <= 130:
        category = "distractor"
    else:
        category = "unanswerable"
    answerable = category != "unanswerable"
    return {
        "query_id": f"mf-{number:03d}", "question": f"Câu {number}?",
        "category": category, "answerable": answerable,
        "reference_answer": f"Đáp án {number}" if answerable else None,
        "required_facts": [f"Ý {number}"] if answerable else [],
        "accepted_equivalents": [], "evidence_quotes": [], "source_paths": [],
        "evidence_groups": [], "relevant_chunk_ids": [],
        "unanswerability_rationale": None,
    }


def _row(case: dict, method: str, failed: bool) -> dict:
    return {
        "query_id": case["query_id"], "question": case["question"],
        "category": case["category"], "answerable": case["answerable"],
        "retrieval_method": method,
        "status": "generation_error" if failed else "completed",
        "error": {"type": "LLMUnavailable", "stage": "generation_error"} if failed else None,
        "generated_answer": None if failed else "Câu trả lời giả lập",
        "retrieved_chunks": [], "prompt_documents": [], "cited_chunk_ids": [],
        "truncated_chunk_ids": [], "omitted_chunk_ids": [],
        "citation_id_validity": None if failed else True,
        "insufficient_information": None if failed else False,
        "timings_ms": {"retrieval": 1.0, "generation": 2.0, "total": 3.0},
        "model_name": "fake-local",
    }


@pytest.fixture
def prepared(tmp_path: Path):
    cases = [_case(number) for number in range(1, 151)]
    fixture = tmp_path / "cases.jsonl"
    fixture.write_text("".join(json.dumps(case, ensure_ascii=False) + "\n"
                               for case in cases), encoding="utf-8")
    digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
    run = FullMeetingRunStore(tmp_path / "full_v3_groq20b", {
        "run_id": "full_v3_groq20b", "fixture_sha256": digest,
        "model_name": "fake-local", "execution": {"max_attempts_per_pair": 3},
    }, create=True)
    failed_method = {"mf-082": "reranker", "mf-106": "reranker",
                     "mf-112": "hybrid", "mf-138": "reranker", "mf-149": "reranker"}
    for case in cases:
        for method in ("hybrid", "reranker"):
            query_id = case["query_id"]
            batch_id = (int(query_id[-3:]) - 1) // 10 + 1
            number = run.reserve(method, query_id, batch_id, 1000.0)
            run.save(_row(case, method, failed_method.get(query_id) == method),
                     method, query_id, number, batch_id)
    return cases, fixture, run, run.directory / "cohorts" / COHORT_ID


def test_quality_cohort_has_145_paired_cases_and_review_files(prepared):
    cases, fixture, run, output = prepared
    old_manifest = (run.directory / "manifest.json").read_bytes()
    old_result = run._paths("hybrid", "mf-001", 1)[1].read_bytes()
    cohort = build_quality_cohort(cases, fixture, run, output)
    assert cohort["original"] == {"questions": 150, "pairs": 300,
                                  "completed": 295, "success_rate": "295/300 (98.33%)"}
    assert cohort["cohort"]["questions"] == 145
    assert cohort["cohort"]["method_counts"] == {"hybrid": 145, "reranker": 145}
    assert cohort["cohort"]["category_counts"] == {
        "single_fact": 40, "paraphrased": 30, "multi_hop": 24,
        "temporal": 18, "distractor": 15, "unanswerable": 18,
    }
    assert {item["query_id"] for item in cohort["excluded"]} == EXCLUDED_QUERY_IDS
    assert len(cohort["pair_sources"]) == 290
    assert len({(item["query_id"], item["method"])
                for item in cohort["pair_sources"]}) == 290
    assert ({item["query_id"] for item in cohort["pair_sources"]
             if item["method"] == "hybrid"}
            == {item["query_id"] for item in cohort["pair_sources"]
                if item["method"] == "reranker"})
    for source in cohort["pair_sources"]:
        assert source["query_id"] not in EXCLUDED_QUERY_IDS
        assert sha256_file(run.directory / source["result_path"]) == source["result_sha256"]
    assert (run.directory / "manifest.json").read_bytes() == old_manifest
    assert run._paths("hybrid", "mf-001", 1)[1].read_bytes() == old_result
    index = (output / "index.md").read_text(encoding="utf-8")
    assert index.count("- [mf-") == 145
    for query_id in EXCLUDED_QUERY_IDS:
        assert f"- [{query_id}]" not in index
    assert len(list((run.directory / "review_exports").glob("batch_*"))) == 15
    scores = next((run.directory / "review_exports").glob("batch_01_*/scores.json"))
    payload = json.loads(scores.read_text(encoding="utf-8"))
    assert payload["cases"][0]["methods"]["hybrid"]["scores"]["review_status"] == "not_evaluated"
    assert payload["cases"][0]["methods"]["reranker"]["scores"]["review_status"] == "not_evaluated"
    assert list((run.directory / "judgments").rglob("*.json")) == []


def test_quality_cohort_is_idempotent_and_rejects_changed_result(prepared):
    cases, fixture, run, output = prepared
    build_quality_cohort(cases, fixture, run, output)
    old_cohort = (output / "manifest.json").read_bytes()
    assert build_quality_cohort(cases, fixture, run, output)
    assert (output / "manifest.json").read_bytes() == old_cohort
    row_path = run._paths("hybrid", "mf-001", 1)[1]
    row = json.loads(row_path.read_text(encoding="utf-8"))
    row["status"] = "generation_error"
    row_path.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="295/300"):
        build_quality_cohort(cases, fixture, run, output)
    assert (output / "manifest.json").read_bytes() == old_cohort


def test_quality_cohort_rejects_fixture_hash_change(prepared):
    cases, fixture, run, output = prepared
    fixture.write_bytes(fixture.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="hash"):
        build_quality_cohort(cases, fixture, run, output)
    assert not output.exists()


def test_quality_cohort_rejects_swapped_failure_with_same_295_total(prepared):
    cases, fixture, run, output = prepared
    failed_path = run._paths("reranker", "mf-082", 1)[1]
    failed = json.loads(failed_path.read_text(encoding="utf-8"))
    failed.update(status="completed", error=None,
                  generated_answer="Đáp án giả lập", citation_id_validity=True,
                  insufficient_information=False)
    failed_path.write_text(json.dumps(failed), encoding="utf-8")
    completed_path = run._paths("hybrid", "mf-001", 1)[1]
    completed = json.loads(completed_path.read_text(encoding="utf-8"))
    completed.update(status="generation_error",
                     error={"type": "LLMUnavailable", "stage": "generation_error"},
                     generated_answer=None, citation_id_validity=None,
                     insufficient_information=None)
    completed_path.write_text(json.dumps(completed), encoding="utf-8")
    assert run.inspect(cases)["completed"] == 295
    with pytest.raises(ValueError, match="Cohort thiếu cặp completed"):
        build_quality_cohort(cases, fixture, run, output)
    assert not output.exists()
