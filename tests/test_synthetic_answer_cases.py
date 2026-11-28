"""Check M7.1 synthetic fixtures without running retrieval or generation."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from support_rag.generation.grounding import build_prompt
from support_rag.core.models import SearchHit, SearchOutput


CASES_PATH = Path(__file__).resolve().parent / "fixtures/answer_eval_cases.jsonl"
EXPECTED_CATEGORIES = {
    "sufficient": 4,
    "insufficient": 4,
    "multiple_conditions": 4,
    "distractor": 3,
    "contradictory": 3,
    "hallucination_risk": 3,
    "prompt_injection": 3,
}


def load_cases() -> list[dict]:
    return [json.loads(line) for line in CASES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_synthetic_cases_have_consistent_schema_and_ids() -> None:
    cases = load_cases()
    assert len(cases) == 24
    assert Counter(case["category"] for case in cases) == EXPECTED_CATEGORIES
    assert Counter(case["expected_behavior"] for case in cases) == {"answer": 16, "abstain": 8}
    assert len({case["case_id"] for case in cases}) == len(cases)
    all_doc_ids = []
    required_fields = {
        "case_id", "category", "question", "documents", "reference_answer",
        "expected_behavior", "supporting_doc_ids",
    }
    for case in cases:
        assert set(case) == required_fields
        assert case["case_id"].startswith("syn-")
        assert isinstance(case["question"], str) and case["question"].strip()
        assert "csconda" not in json.dumps(case, ensure_ascii=False).lower()
        documents = case["documents"]
        assert documents
        doc_ids = {document["doc_id"] for document in documents}
        assert len(doc_ids) == len(documents)
        assert all(set(document) == {"doc_id", "text"} and document["text"].strip() for document in documents)
        assert all(doc_id.startswith("syn-") for doc_id in doc_ids)
        assert set(case["supporting_doc_ids"]).issubset(doc_ids)
        if case["expected_behavior"] == "answer":
            assert isinstance(case["reference_answer"], str) and case["reference_answer"].strip()
            assert case["supporting_doc_ids"]
        else:
            assert case["reference_answer"] is None
        all_doc_ids.extend(doc_ids)
    assert len(all_doc_ids) == len(set(all_doc_ids))


def test_oracle_documents_fit_existing_prompt_budget() -> None:
    for case in load_cases():
        hits = tuple(
            SearchHit(rank, doc["doc_id"], doc["text"], 1.0)
            for rank, doc in enumerate(case["documents"], 1)
        )
        retrieval = SearchOutput(
            query=case["question"], mode="fast", results=hits,
            score_type="rrf", candidate_count=len(hits), truncated_pairs=0,
            timings_ms={"total": 0.0},
        )
        prompt = build_prompt(case["question"], retrieval)
        assert prompt.included_doc_ids == tuple(doc["doc_id"] for doc in case["documents"])
        assert prompt.truncated_doc_ids == prompt.omitted_doc_ids == ()
