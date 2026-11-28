"""Kiểm thử M8.4c.2a với KB/LLM giả; không nạp model và không gọi Gemini."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from support_rag.evaluation.answer.meeting_metrics import (
    summarize_manual_judgments, summarize_meeting_answers,
)
from support_rag.evaluation.answer.meeting_runner import (
    MeetingAnswerRunStore, PromptCapture, SearchCapture,
    build_unavailable_retry_metadata, ensure_review_plan, run_meeting_answer_case,
    run_meeting_answers, select_meeting_cases, select_meeting_pairs,
)
from support_rag.generation.grounding import LLMTimeout, LLMUnavailable
from support_rag.generation.groq_client import GroqHTTPError
from support_rag.services.answer import KnowledgeBaseAnswerService
from support_rag.services.retrieval import KnowledgeBaseHit, KnowledgeBaseSearchOutput


CID = "kb-meeting_full-chunk-" + "a" * 64
OTHER = "kb-meeting_full-chunk-" + "b" * 64


def case(query_id: str = "mf-test", *, answerable: bool = True) -> dict:
    return {"query_id": query_id, "question": "Ai đề xuất giải pháp?", "category": "single_fact",
            "answerable": answerable, "reference_answer": "Nam đề xuất giải pháp." if answerable else None,
            "required_facts": ["Nam đề xuất giải pháp."] if answerable else [],
            "accepted_equivalents": ["Giải pháp do Nam đề xuất."] if answerable else [],
            "evidence_groups": [{"fact_id": "f1", "alternative_chunk_ids": [CID]}] if answerable else []}


class FakeRetrieval:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int]] = []
        self.error: Exception | None = None
        self.long_context = False

    def search(self, query: str, method: str, top_k: int) -> KnowledgeBaseSearchOutput:
        self.calls.append((query, method, top_k))
        if self.error:
            raise self.error
        if self.long_context:
            ids = [CID] + ["kb-meeting_full-chunk-" + character * 64 for character in "cde"] + [OTHER]
            hits = tuple(KnowledgeBaseHit(cid, "Nội dung tài liệu. " * 200, 0.8, rank,
                                          f"kb-doc-{rank}", "nguon/" + "x" * 1100,
                                          (), None, None, rank - 1)
                         for rank, cid in enumerate(ids, 1))
        else:
            hits = (KnowledgeBaseHit(CID, "Nam đề xuất giải pháp.", 0.8, 1, "kb-doc-1",
                                     "meeting_01.md", (), None, None, 0),)
        return KnowledgeBaseSearchOutput("meeting_full", query, method, hits, "rrf", len(hits), 0, 1.5)


class FakeLLM:
    model_name = "fake-local"

    def __init__(self, *, source: str = CID, abstain: bool = False,
                 answer: str = "Nam đề xuất giải pháp.", error: Exception | None = None) -> None:
        self.source, self.abstain, self.answer, self.error = source, abstain, answer, error
        self.calls = 0

    def generate(self, system: str, user: str) -> str:
        self.calls += 1
        assert json.loads(user)["question"] == "Ai đề xuất giải pháp?"
        if self.error:
            raise self.error
        return json.dumps({"answer": self.answer, "sources": [] if self.abstain else [self.source],
                           "insufficient_context": self.abstain}, ensure_ascii=False)


def setup(llm: FakeLLM | None = None):
    retrieval = FakeRetrieval()
    search = SearchCapture(retrieval)
    prompt = PromptCapture(llm or FakeLLM())
    service = KnowledgeBaseAnswerService(search, prompt, allow_external_context=True)
    return service, search, prompt, retrieval


def test_valid_answer_captures_real_prompt_and_metadata():
    service, search, prompt, retrieval = setup()
    row = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    assert retrieval.calls == [("Ai đề xuất giải pháp?", "hybrid", 5)]
    assert row["status"] == "completed" and row["citation_id_validity"] is True
    assert row["prompt_chunk_ids"] == row["cited_chunk_ids"] == [CID]
    assert row["prompt_documents"][0]["text"] == "Nam đề xuất giải pháp."
    assert row["source_metadata"][0]["source_path"] == "meeting_01.md"
    assert row["retrieved_chunks"][0]["text"] == "Nam đề xuất giải pháp."
    assert row["reference_answer"] == "Nam đề xuất giải pháp."
    assert row["evidence_groups_in_prompt"] == 1
    assert row["semantic_evaluation"]["status"] == "not_evaluated"
    assert row["timings_ms"]["retrieval"] >= 0


@pytest.mark.parametrize("source", ["kb-meeting_full-chunk-" + "f" * 64, OTHER])
def test_citation_outside_prompt_is_rejected(source):
    service, search, prompt, _ = setup(FakeLLM(source=source))
    row = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    assert row["status"] == "citation_error"
    assert row["citation_id_validity"] is False
    assert row["prompt_chunk_ids"] == [CID] and row["generated_answer"] is None
    assert source in row["raw_generation"]
    assert row["error"]["type"] == "InvalidLLMResponse"


def test_citation_to_retrieved_but_omitted_chunk_is_rejected():
    service, search, prompt, retrieval = setup(FakeLLM(source=OTHER))
    retrieval.long_context = True
    row = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    assert OTHER in row["retrieved_chunk_ids"]
    assert OTHER not in row["prompt_chunk_ids"]
    assert row["status"] == "citation_error" and row["citation_id_validity"] is False


def test_wrong_answer_with_valid_citation_has_no_fabricated_correctness():
    service, search, prompt, _ = setup(FakeLLM(answer="Lan đề xuất giải pháp."))
    row = run_meeting_answer_case(case(), "reranker", service, search, prompt)
    assert row["citation_id_validity"] is True
    assert row["generated_answer"] == "Lan đề xuất giải pháp."
    assert row["semantic_evaluation"]["answer_correctness"] is None


@pytest.mark.parametrize("answerable", [False, True])
def test_refusal_counts_differ_by_ground_truth(answerable):
    service, search, prompt, _ = setup(FakeLLM(abstain=True))
    row = run_meeting_answer_case(case(answerable=answerable), "hybrid", service, search, prompt)
    summary = summarize_meeting_answers([row])["hybrid"]
    assert row["status"] == "completed" and row["cited_chunk_ids"] == []
    assert summary["refusal"]["fp" if answerable else "tp"] == 1


def test_timeout_and_retrieval_error_are_separate():
    service, search, prompt, retrieval = setup(FakeLLM(error=LLMTimeout("timeout")))
    timeout = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    assert timeout["status"] == "generation_error" and timeout["generated_answer"] is None
    retrieval.error = RuntimeError("offline retrieval failed")
    failure = run_meeting_answer_case(case("mf-other"), "hybrid", service, search, prompt)
    assert failure["status"] == "retrieval_error" and failure["prompt_documents"] == []
    summary = summarize_meeting_answers([timeout, failure])["hybrid"]
    assert summary["completed"] == 0 and summary["latency_ms"]["total"]["p50_ms"] is None


def test_groq_error_row_keeps_safe_labels_without_provider_message():
    failure = LLMUnavailable("Groq model or service is unavailable.")
    failure.__cause__ = GroqHTTPError(400, provider_error_type="invalid_request_error",
                                    provider_error_hint="schema_mismatch")
    service, search, prompt, _ = setup(FakeLLM(error=failure))
    result = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    assert result["error"] == {
        "type": "LLMUnavailable", "stage": "generation_error", "http_status": 400,
        "provider_error_type": "invalid_request_error", "provider_error_hint": "schema_mismatch",
    }


def test_generation_error_preserves_actual_prompt_truncation():
    failure = LLMUnavailable("provider rejected request")
    service, search, prompt, retrieval = setup(FakeLLM(error=failure))
    retrieval.long_context = True
    result = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    original = {item["chunk_id"]: item["text"] for item in result["retrieved_chunks"]}
    expected_truncated = [item["doc_id"] for item in result["prompt_documents"]
                          if item["text"] != original[item["doc_id"]]]
    assert result["status"] == "generation_error"
    assert result["truncated_chunk_ids"] == expected_truncated
    assert expected_truncated
    assert result["omitted_chunk_ids"] == [
        chunk_id for chunk_id in result["retrieved_chunk_ids"]
        if chunk_id not in result["prompt_chunk_ids"]]


def test_resume_keeps_saved_query_and_recovers_missing_template(tmp_path: Path):
    service, search, prompt, retrieval = setup()
    store = MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "fixed", "model": "fake"})
    cases = [case("mf-one"), case("mf-two")]
    rows, summary = run_meeting_answers(cases, ["hybrid"], service, search, prompt, store,
                                        max_new_requests=1)
    assert len(rows) == 1 and summary["run_progress"]["saved"] == 1
    assert store.has_attempt("hybrid", "mf-one")
    assert summary["hybrid"]["completion_rate"] == 0.5
    assert summary["hybrid"]["citation_id_validity"]["denominator"] == 2
    saved = tmp_path / "rows/hybrid/mf-one.json"
    before = saved.read_bytes()
    (tmp_path / "review_templates/hybrid/mf-one.json").unlink()
    rows, summary = run_meeting_answers(cases, ["hybrid"], service, search, prompt, store,
                                        max_new_requests=1)
    assert saved.read_bytes() == before and len(retrieval.calls) == 2
    assert summary["run_progress"] == {"selected_cases_per_method": 2,
                                       "planned": 2, "saved": 2, "new_requests": 1}
    assert (tmp_path / "review_templates/hybrid/mf-one.json").exists()
    template = json.loads((tmp_path / "review_templates/hybrid/mf-one.json").read_text())
    assert template["semantic_status"] == "not_evaluated"
    assert template["refusal_behavior"] is None
    with pytest.raises(ValueError, match="metadata"):
        MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "different"})
    with pytest.raises(FileExistsError):
        store.save_case(rows[0], cases[0])


def test_request_limit_keeps_methods_paired_by_query(tmp_path: Path):
    service, search, prompt, retrieval = setup()
    store = MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "fixed"})
    cases = [case("mf-one"), case("mf-two")]
    rows, summary = run_meeting_answers(cases, ["hybrid", "reranker"], service, search, prompt,
                                        store, max_new_requests=2)
    assert [(row["query_id"], row["retrieval_method"]) for row in rows] == [
        ("mf-one", "hybrid"), ("mf-one", "reranker")]
    assert summary["hybrid"]["planned"] == summary["reranker"]["planned"] == 2
    assert summary["run_progress"]["new_requests"] == 2


def test_explicit_case_selection_is_exact_and_ordered():
    cases = [case("mf-one"), case("mf-two"), case("mf-three")]
    assert [item["query_id"] for item in select_meeting_cases(
        cases, case_ids=["mf-three", "mf-one"])] == ["mf-three", "mf-one"]
    with pytest.raises(ValueError):
        select_meeting_cases(cases, case_ids=["mf-one", "mf-one"])
    with pytest.raises(ValueError):
        select_meeting_cases(cases, case_ids=["mf-missing"])
    with pytest.raises(ValueError):
        select_meeting_cases(cases, case_ids=["mf-one"], case_limit=1)


def test_orphan_attempt_stops_resume_before_any_call(tmp_path: Path):
    store = MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "fixed"})
    store.reserve_attempt("hybrid", "mf-one")
    assert store.inspect_pairs([case("mf-one")], ["hybrid"]) == {
        "planned": 1, "saved": 0, "attempted": 1,
        "remaining_unattempted": 0, "orphan_attempts": ["hybrid/mf-one"]}
    service, search, prompt, retrieval = setup()
    with pytest.raises(RuntimeError, match="không tự gọi lại API"):
        run_meeting_answers([case("mf-one")], ["hybrid"], service, search, prompt, store)
    assert retrieval.calls == []


def test_review_plan_has_all_pairs_and_is_immutable(tmp_path: Path):
    cases = [case("mf-one"), case("mf-two", answerable=False)]
    path = tmp_path / "pilot_review_plan.json"
    plan = ensure_review_plan(path, cases, ["hybrid", "reranker"])
    assert plan["planned"] == 4
    assert [(x["query_id"], x["retrieval_method"]) for x in plan["items"]] == [
        ("mf-one", "hybrid"), ("mf-one", "reranker"),
        ("mf-two", "hybrid"), ("mf-two", "reranker")]
    assert all(x["semantic_status"] == "not_evaluated" and x["correctness_0_2"] is None
               for x in plan["items"])
    original = path.read_bytes()
    ensure_review_plan(path, cases, ["hybrid", "reranker"])
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="không ghi đè"):
        ensure_review_plan(path, cases[:1], ["hybrid", "reranker"])


def test_corrupt_saved_row_fails_without_rescoring(tmp_path: Path):
    store = MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "fixed"})
    path = tmp_path / "rows/hybrid/mf-one.json"
    path.parent.mkdir(parents=True)
    path.write_text("{broken", encoding="utf-8")
    service, search, prompt, retrieval = setup()
    with pytest.raises(json.JSONDecodeError):
        run_meeting_answers([case("mf-one")], ["hybrid"], service, search, prompt, store)
    assert retrieval.calls == []


def test_run_store_rejects_path_traversal(tmp_path: Path):
    store = MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "fixed"})
    with pytest.raises(ValueError, match="đường dẫn"):
        store.read_case("hybrid", "../outside")


def test_manual_metrics_require_explicit_labels():
    service, search, prompt, _ = setup(FakeLLM(answer="Sai nhưng có citation hợp lệ."))
    row = run_meeting_answer_case(case(), "hybrid", service, search, prompt)
    key = ("hybrid", "mf-test")
    assert summarize_manual_judgments([row], {})["answer_correctness"] is None
    judged = summarize_manual_judgments([row], {key: {
        "correctness_0_2": 0, "faithfulness_supported": 0, "faithfulness_claims": 1,
        "citation_support_supported": 0, "citation_support_claims": 1,
    }})
    assert judged["status"] == "evaluated"
    assert judged["answer_correctness"] == judged["faithfulness"] == judged["citation_support"] == 0
    with pytest.raises(ValueError):
        summarize_manual_judgments([row], {key: {"correctness_0_2": 3}})


def test_targeted_pairs_only_score_selected_pair_and_resume(tmp_path: Path):
    service, search, prompt, retrieval = setup()
    cases = [case("mf-one"), case("mf-two")]
    methods = ["hybrid", "reranker"]
    selected = [("reranker", "mf-two")]
    assert select_meeting_pairs(cases, methods, selected) == selected
    with pytest.raises(ValueError, match="Retry pairs"):
        select_meeting_pairs(cases, methods, [("hybrid", "mf-one"), ("hybrid", "mf-one")])
    with pytest.raises(ValueError, match="Retry pairs"):
        select_meeting_pairs(cases, methods, [("hybrid", "mf-missing")])
    store = MeetingAnswerRunStore(tmp_path, {"fixture_sha256": "fixed"})
    rows, summary = run_meeting_answers(cases, methods, service, search, prompt, store,
                                        selected_pairs=selected, max_new_requests=1)
    assert [(row["retrieval_method"], row["query_id"]) for row in rows] == selected
    assert prompt.llm.calls == 1
    assert summary["run_progress"]["planned"] == 1
    assert summary["hybrid"]["planned"] == 0 and summary["reranker"]["planned"] == 1
    assert store.inspect_pairs(cases, methods, selected)["attempted"] == 1
    rows, summary = run_meeting_answers(cases, methods, service, search, prompt, store,
                                        selected_pairs=selected, max_new_requests=1)
    assert summary["run_progress"]["new_requests"] == 0 and prompt.llm.calls == 1


def test_retry_parent_requires_complete_matching_unavailable_rows(tmp_path: Path):
    parent_path = tmp_path / "parent"
    manifest = {"fixture_sha256": "fixed"}
    parent = MeetingAnswerRunStore(parent_path, manifest)
    service, search, prompt, _ = setup()
    cases = [case("mf-one"), case("mf-two")]
    for item in cases:
        for method in ("hybrid", "reranker"):
            parent.reserve_attempt(method, item["query_id"])
            row = run_meeting_answer_case(item, method, service, search, prompt)
            if method == "reranker" and item["query_id"] == "mf-two":
                row["status"] = "generation_error"
                row["error"] = {"stage": "generation_error", "type": "LLMUnavailable"}
            parent.save_case(row, item)
    selected = [("reranker", "mf-two")]
    metadata = build_unavailable_retry_metadata(parent_path, manifest, cases,
                                                ("hybrid", "reranker"), selected)
    assert metadata["reason"] == "LLMUnavailable"
    assert metadata["pairs"] == [["reranker", "mf-two"]]
    assert len(metadata["parent_row_sha256"]) == 4
    with pytest.raises(ValueError, match="không khớp"):
        build_unavailable_retry_metadata(parent_path, manifest, cases,
                                         ("hybrid", "reranker"), [("hybrid", "mf-one")])
    with pytest.raises(ValueError, match="metadata"):
        build_unavailable_retry_metadata(parent_path, {"fixture_sha256": "changed"}, cases,
                                         ("hybrid", "reranker"), selected)
    (parent_path / "rows/hybrid/mf-one.json").unlink()
    with pytest.raises(ValueError, match="chưa có đủ"):
        build_unavailable_retry_metadata(parent_path, manifest, cases,
                                         ("hybrid", "reranker"), selected)
