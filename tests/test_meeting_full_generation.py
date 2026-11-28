"""Offline: full batch, retry journal và phiếu chấm Meeting Full."""

from __future__ import annotations

import json
import hashlib
from pathlib import Path

import pytest

from support_rag.evaluation.answer import full_run
from support_rag.evaluation.answer.full_run import (
    ExecutionTokenBudget, FullMeetingRunStore, exclusive_run_lock, is_retryable,
    is_manual_http_400_retry, is_manual_validation_retry, run_full_batch,
    run_full_remaining,
    select_full_batch, wait_for_rate_slot,
)
from support_rag.evaluation.answer.manual_review import (
    export_review_batch, import_review_batch, review_batch_payload, summarize_manual_full,
)
from support_rag.evaluation.answer.recovery_policy import (
    POLICY_ID, load_recovery_policy, policy_path, policy_sha256,
    prepare_recovery_policy,
    GROQ_BUDGET_POLICY_ID, groq_budget_path, load_groq_budget_policy,
    prepare_groq_budget_policy,
    TRANSPORT_RECOVERY_ID, TRANSPORT_RECOVERY_PAIRS,
    load_transport_recovery_policy, prepare_transport_recovery_policy,
    transport_recovery_path,
)


def _four_transport_failures(run: FullMeetingRunStore) -> None:
    """Tạo đúng trạng thái lịch sử đã được duyệt, không gọi provider."""
    for method, query_id in sorted(TRANSPORT_RECOVERY_PAIRS):
        case = cases()[int(query_id[-3:]) - 1]
        for number in range(1, 4):
            run.reserve(method, query_id, (int(query_id[-3:]) - 1) // 10 + 1,
                        1000.0 + number)
            result = row(case, method, status="generation_error")
            result["model_name"] = "openai/gpt-oss-20b"
            run.save(result, method, query_id, number,
                     (int(query_id[-3:]) - 1) // 10 + 1)


def test_transport_recovery_policy_is_targeted_and_append_only(tmp_path: Path):
    run = groq_store(tmp_path)
    _four_transport_failures(run)
    manifest_bytes = (run.directory / "manifest.json").read_bytes()
    old_row = run._paths("hybrid", "mf-112", 3)[1]
    old_bytes = old_row.read_bytes()
    policy = prepare_transport_recovery_policy(run.directory, run.manifest,
                                                attempts=12, completed=0)
    policy_bytes = transport_recovery_path(run.directory).read_bytes()
    assert policy["policy_id"] == TRANSPORT_RECOVERY_ID
    assert policy["max_attempts_per_pair"] == 5
    assert set(policy["pairs"]) == {f"{method}/{query_id}"
                                    for method, query_id in TRANSPORT_RECOVERY_PAIRS}
    assert prepare_transport_recovery_policy(run.directory, run.manifest,
                                             attempts=13, completed=1) == policy
    assert transport_recovery_path(run.directory).read_bytes() == policy_bytes
    assert (run.directory / "manifest.json").read_bytes() == manifest_bytes
    assert old_row.read_bytes() == old_bytes
    altered = json.loads(old_bytes)
    altered["status"] = "completed"
    old_row.write_text(json.dumps(altered), encoding="utf-8")
    with pytest.raises(ValueError, match="lỗi transport đủ điều kiện"):
        load_transport_recovery_policy(run.directory, run.manifest)


def test_transport_recovery_uses_only_selected_pair_and_stops_at_five(tmp_path: Path, monkeypatch):
    run = groq_store(tmp_path)
    _four_transport_failures(run)
    policy = prepare_transport_recovery_policy(run.directory, run.manifest,
                                                attempts=12, completed=0)
    original = [p.read_bytes() for p in run._paths("hybrid", "mf-112", 3)]
    calls = []

    def fake(case, method, *_):
        calls.append((method, case["query_id"]))
        result = row(case, method, status="generation_error", code=503)
        result["model_name"] = "openai/gpt-oss-20b"
        return result

    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    selected = frozenset({("hybrid", "mf-112")})
    options = dict(max_requests=1, max_total_attempts=900,
                   requests_per_minute=60, requests_per_day=400,
                   transport_recovery_policy=policy,
                   transport_recovery_pairs=selected)
    first = run_full_batch(cases(), 12, run, None, None, None,
                           clock=lambda: 2000.0, **options)
    assert first["run_progress"]["new_requests"] == 1
    marker, result = run.history("hybrid", "mf-112")[-1]
    assert marker["retry_reason"] == "transport_recovery_retry"
    assert result["execution"]["transport_recovery_id"] == TRANSPORT_RECOVERY_ID
    assert [p.read_bytes() for p in run._paths("hybrid", "mf-112", 3)] == original
    assert len(run.history("reranker", "mf-106")) == 3
    second = run_full_batch(cases(), 12, run, None, None, None,
                            clock=lambda: 2100.0, **options)
    assert second["run_progress"]["new_requests"] == 1
    assert len(run.history("hybrid", "mf-112")) == 5
    third = run_full_batch(cases(), 12, run, None, None, None,
                           clock=lambda: 2200.0, **options)
    assert third["run_progress"]["new_requests"] == 0
    assert calls == [("hybrid", "mf-112"), ("hybrid", "mf-112")]


def test_transport_recovery_never_retries_validation_or_unselected_pair(tmp_path: Path, monkeypatch):
    run = groq_store(tmp_path)
    _four_transport_failures(run)
    policy = prepare_transport_recovery_policy(run.directory, run.manifest,
                                                attempts=12, completed=0)
    calls = []

    def invalid(case, method, *_):
        calls.append((method, case["query_id"]))
        result = row(case, method, status="generation_error")
        result["error"]["type"] = "InvalidLLMResponse"
        result["model_name"] = "openai/gpt-oss-20b"
        return result

    monkeypatch.setattr(full_run, "run_meeting_answer_case", invalid)
    selected = frozenset({("reranker", "mf-138")})
    options = dict(max_requests=1, max_total_attempts=900,
                   requests_per_minute=60, requests_per_day=400,
                   transport_recovery_policy=policy,
                   transport_recovery_pairs=selected)
    run_full_batch(cases(), 14, run, None, None, None, clock=lambda: 2000.0, **options)
    run_full_batch(cases(), 14, run, None, None, None, clock=lambda: 2100.0, **options)
    assert calls == [("reranker", "mf-138")]
    assert len(run.history("reranker", "mf-138")) == 4
    assert len(run.history("reranker", "mf-149")) == 3
    with pytest.raises(ValueError, match="Transport recovery"):
        run_full_batch(cases(), 14, run, None, None, None,
                       clock=lambda: 2200.0,
                       **{**options, "transport_recovery_policy": None})


def test_transport_recovery_skips_completed_and_keeps_other_pairs_at_three(tmp_path: Path, monkeypatch):
    run = groq_store(tmp_path)
    _four_transport_failures(run)
    policy = prepare_transport_recovery_policy(run.directory, run.manifest,
                                                attempts=12, completed=0)
    calls = []

    def completed(case, method, *_):
        calls.append((method, case["query_id"]))
        result = row(case, method)
        result["model_name"] = "openai/gpt-oss-20b"
        return result

    monkeypatch.setattr(full_run, "run_meeting_answer_case", completed)
    selected = frozenset({("reranker", "mf-106")})
    options = dict(max_requests=1, max_total_attempts=900,
                   requests_per_minute=60, requests_per_day=400,
                   transport_recovery_policy=policy,
                   transport_recovery_pairs=selected, clock=lambda: 2000.0)
    run_full_batch(cases(), 11, run, None, None, None, **options)
    run_full_batch(cases(), 11, run, None, None, None, **options)
    assert calls == [("reranker", "mf-106")]
    assert len(run.history("reranker", "mf-106")) == 4
    assert run.history("reranker", "mf-106")[-1][1]["status"] == "completed"
    case = cases()[0]
    for number in range(1, 4):
        run.reserve("hybrid", "mf-001", 1, 1000.0 + number)
        result = row(case, "hybrid", status="generation_error")
        result["model_name"] = "openai/gpt-oss-20b"
        run.save(result, "hybrid", "mf-001", number, 1)
    with pytest.raises(ValueError, match="hết số attempts"):
        run.reserve("hybrid", "mf-001", 1, 3000.0)


def cases() -> list[dict]:
    return [{"query_id": f"mf-{i:03d}", "question": f"Câu {i}?", "category": "single_fact",
             "answerable": True, "reference_answer": f"Đáp án {i}",
             "required_facts": [f"Đáp án {i}"], "accepted_equivalents": [],
             "evidence_quotes": [], "source_paths": [], "evidence_groups": [],
             "relevant_chunk_ids": [], "unanswerability_rationale": None}
            for i in range(1, 151)]


def row(case: dict, method: str, *, status: str = "completed", code: int | None = None) -> dict:
    error = None if status == "completed" else {"stage": status,
        "type": "LLMUnavailable" if status == "generation_error" else "InvalidLLMResponse"}
    if error and code is not None:
        error["http_status"] = code
    return {"query_id": case["query_id"], "question": case["question"],
            "category": case["category"], "answerable": True, "retrieval_method": method,
            "status": status, "error": error, "citation_id_validity": status == "completed",
            "insufficient_information": False if status == "completed" else None,
            "generated_answer": "Đáp án có căn cứ" if status == "completed" else None,
            "retrieved_chunks": [{"chunk_id": "doc-1", "text": "Nội dung bằng chứng",
                                  "source_path": "synthetic.md", "rank": 1, "score": 1.0}],
            "prompt_documents": [{"doc_id": "doc-1", "text": "Nội dung bằng chứng",
                                  "source_path": "synthetic.md"}],
            "cited_chunk_ids": ["doc-1"] if status == "completed" else [],
            "truncated_chunk_ids": [], "omitted_chunk_ids": [],
            "model_name": "fake-local",
            "timings_ms": {"retrieval": 1.0, "generation": 2.0, "total": 3.0}}


def store(tmp_path: Path) -> FullMeetingRunStore:
    return FullMeetingRunStore(tmp_path / "full_v1", {"run_id": "full_v1",
                                "fixture_sha256": "fixed"}, create=True)


def recovery_store(tmp_path: Path) -> FullMeetingRunStore:
    manifest = {
        "run_id": "full_v1", "scope": "full_150_by_2", "model_name": "fake-local",
        "fixture_sha256": "fixed",
        "generation": {"timeout_seconds": 15, "max_attempts": 1,
                       "max_output_tokens": 512, "temperature": 0},
        "execution": {"batch_questions": 10, "max_attempts_per_pair": 3,
                      "max_total_attempts": 360, "requests_per_minute": 5,
                      "requests_per_day": 400},
    }
    return FullMeetingRunStore(tmp_path / "full_v1", manifest, create=True)


def groq_store(tmp_path: Path) -> FullMeetingRunStore:
    manifest = {
        "run_id": "full_v3_groq20b", "scope": "full_150_by_2",
        "provider": "groq", "model_name": "openai/gpt-oss-20b",
        "fixture_sha256": "fixed",
        "execution": {"max_total_attempts": 900, "max_attempts_per_pair": 3,
                      "requests_per_minute": 60, "requests_per_day": 400,
                      "tokens_per_minute": 1000000, "tokens_per_day": 180000,
                      "estimated_tokens_per_request": 4000},
    }
    return FullMeetingRunStore(tmp_path / "full_v3_groq20b", manifest, create=True)


def test_groq_budget_policy_is_append_only_and_preserves_manifest(tmp_path: Path):
    run = groq_store(tmp_path)
    original = (run.directory / "manifest.json").read_bytes()
    with pytest.raises(ValueError):
        prepare_groq_budget_policy(run.directory, run.manifest,
                                   provider_tokens_per_day=180000, attempts=0, completed=0)
    policy = prepare_groq_budget_policy(run.directory, run.manifest,
                                        provider_tokens_per_day=184000, attempts=0, completed=0)
    policy_bytes = groq_budget_path(run.directory).read_bytes()
    assert policy["policy_id"] == GROQ_BUDGET_POLICY_ID
    assert policy["max_tokens_per_execution"] == 180000
    assert policy["manifest_sha256"] == hashlib.sha256(original).hexdigest()
    assert prepare_groq_budget_policy(run.directory, run.manifest,
                                      provider_tokens_per_day=184000, attempts=1, completed=1) == policy
    assert (run.directory / "manifest.json").read_bytes() == original
    assert groq_budget_path(run.directory).read_bytes() == policy_bytes
    with pytest.raises(ValueError, match="không ghi đè"):
        prepare_groq_budget_policy(run.directory, run.manifest,
                                   provider_tokens_per_day=200000, attempts=0, completed=0)
    (run.directory / "manifest.json").write_text(
        json.dumps(run.manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="policy"):
        load_groq_budget_policy(run.directory, run.manifest)


def test_groq_execution_budget_resumes_without_resetting_provider_quota(
        tmp_path: Path, monkeypatch):
    run = groq_store(tmp_path)
    all_cases = cases()
    policy = prepare_groq_budget_policy(run.directory, run.manifest,
                                        provider_tokens_per_day=184000, attempts=0, completed=0)
    calls = []
    def fake(case, method, *_):
        calls.append((case["query_id"], method))
        result = row(case, method)
        result["model_name"] = "openai/gpt-oss-20b"
        result["usage"] = {"input_tokens": 3500, "output_tokens": 500}
        return result
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    options = dict(max_total_attempts=900, requests_per_minute=60,
                   requests_per_day=400, tokens_per_minute=1000000,
                   tokens_per_day=184000, estimated_tokens_per_request=4000,
                   groq_budget_policy=policy)
    first_budget = ExecutionTokenBudget(180000, "session_one")
    first = run_full_remaining(all_cases, run, None, None, None,
                               max_requests=300, execution_budget=first_budget, **options)
    assert first["run_progress"]["stop_reason"] == "execution_token_cap"
    assert first["run_progress"]["new_requests"] == 45
    assert first_budget.spent == 180000
    assert first["by_policy"][GROQ_BUDGET_POLICY_ID]["attempts"] == 45
    old_marker, old_result = run._paths("hybrid", "mf-001", 1)
    old_bytes = (old_marker.read_bytes(), old_result.read_bytes())
    second_budget = ExecutionTokenBudget(180000, "session_two")
    second = run_full_remaining(all_cases, run, None, None, None,
                                max_requests=2, execution_budget=second_budget, **options)
    assert second["run_progress"]["new_requests"] == 1
    assert second["run_progress"]["stop_reason"] == "daily_token_cap"
    assert second_budget.spent == 4000
    assert len(set(calls)) == 46
    assert (old_marker.read_bytes(), old_result.read_bytes()) == old_bytes
    marker, result = run.history("reranker", "mf-023")[0]
    assert marker["execution_session_id"] == "session_two"
    assert result["execution"]["groq_budget_policy_id"] == GROQ_BUDGET_POLICY_ID
    assert result["execution"]["max_tokens_per_execution"] == 180000


def test_execution_budget_uses_actual_usage_or_estimate():
    budget = ExecutionTokenBudget(180000, "one")
    budget.account({"usage": {"input_tokens": 2500, "output_tokens": 500}}, 4000)
    assert budget.spent == 3000
    budget.account({"usage": None}, 4000)
    assert budget.spent == 7000
    assert budget.can_reserve(173000)
    assert not budget.can_reserve(173001)


def test_manual_validation_retry_is_explicit_and_preserves_history(tmp_path, monkeypatch):
    run = groq_store(tmp_path)
    all_cases = cases()
    bad = row(all_cases[0], "hybrid", status="citation_error")
    bad["error"] = {"stage": "citation_error", "type": "InvalidLLMResponse"}
    bad["model_name"] = "openai/gpt-oss-20b"
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(bad, "hybrid", "mf-001", 1, 1)
    old_paths = run._paths("hybrid", "mf-001", 1)
    old_bytes = tuple(path.read_bytes() for path in old_paths)
    policy = prepare_groq_budget_policy(run.directory, run.manifest,
                                        provider_tokens_per_day=1500000, attempts=1, completed=0)
    calls = []
    def fake(case, method, *_):
        calls.append((method, case["query_id"]))
        result = row(case, method)
        result["model_name"] = "openai/gpt-oss-20b"
        return result
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    options = dict(max_requests=1, max_total_attempts=900,
                   requests_per_minute=60, requests_per_day=400,
                   tokens_per_minute=1000000, tokens_per_day=1500000,
                   estimated_tokens_per_request=4000,
                   groq_budget_policy=policy,
                   execution_budget=ExecutionTokenBudget(180000, "manual_one"),
                   clock=lambda: 2000.0)
    # Mặc định không retry validation; request tiếp theo là cặp khác.
    without = run_full_batch(all_cases, 1, run, None, None, None, **options)
    assert without["run_progress"]["new_requests"] == 1
    assert calls == [("reranker", "mf-001")]
    calls.clear()
    options["execution_budget"] = ExecutionTokenBudget(180000, "manual_two")
    selected = frozenset({("hybrid", "mf-001")})
    with_manual = run_full_batch(all_cases, 1, run, None, None, None,
                                 manual_validation_pairs=selected, **options)
    assert with_manual["run_progress"]["new_requests"] == 1
    assert calls == [("hybrid", "mf-001")]
    assert tuple(path.read_bytes() for path in old_paths) == old_bytes
    marker, saved = run.history("hybrid", "mf-001")[1]
    assert marker["retry_reason"] == "manual_validation_retry"
    assert saved["execution"]["retry_reason"] == "manual_validation_retry"
    assert saved["status"] == "completed"
    assert not is_manual_validation_retry(saved)
    calls.clear()
    options["execution_budget"] = ExecutionTokenBudget(180000, "manual_three")
    again = run_full_batch(all_cases, 1, run, None, None, None,
                           manual_validation_pairs=selected, **options)
    assert again["run_progress"]["new_requests"] == 0
    assert calls == []


def test_manual_validation_retry_excludes_client_error_and_completed():
    assert is_manual_validation_retry({"status": "generation_error",
                                       "error": {"type": "InvalidLLMResponse"}})
    assert not is_manual_validation_retry({"status": "generation_error",
                                           "error": {"type": "LLMUnavailable", "http_status": 400}})
    assert not is_manual_validation_retry({"status": "completed", "error": None})


def test_manual_http_400_diagnostic_is_single_and_append_only(tmp_path, monkeypatch):
    run = groq_store(tmp_path)
    all_cases = cases()
    failed = row(all_cases[0], "hybrid", status="generation_error", code=400)
    failed["model_name"] = "openai/gpt-oss-20b"
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(failed, "hybrid", "mf-001", 1, 1)
    old_paths = run._paths("hybrid", "mf-001", 1)
    old_bytes = tuple(path.read_bytes() for path in old_paths)
    policy = prepare_groq_budget_policy(run.directory, run.manifest,
                                        provider_tokens_per_day=1500000, attempts=1, completed=0)
    calls = []
    def fake(case, method, *_):
        calls.append((method, case["query_id"]))
        result = row(case, method)
        result["model_name"] = "openai/gpt-oss-20b"
        return result
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    options = dict(max_requests=1, max_total_attempts=900,
                   requests_per_minute=60, requests_per_day=400,
                   tokens_per_minute=1000000, tokens_per_day=1500000,
                   estimated_tokens_per_request=4000,
                   groq_budget_policy=policy,
                   execution_budget=ExecutionTokenBudget(180000, "diagnostic_one"),
                   clock=lambda: 2000.0,
                   manual_http_400_pairs=frozenset({("hybrid", "mf-001")}))
    summary = run_full_batch(all_cases, 1, run, None, None, None, **options)
    assert summary["run_progress"]["new_requests"] == 1
    assert calls == [("hybrid", "mf-001")]
    assert tuple(path.read_bytes() for path in old_paths) == old_bytes
    marker, saved = run.history("hybrid", "mf-001")[1]
    assert marker["retry_reason"] == "manual_http_400_diagnostic"
    assert saved["execution"]["retry_reason"] == "manual_http_400_diagnostic"
    calls.clear()
    options["execution_budget"] = ExecutionTokenBudget(180000, "diagnostic_two")
    again = run_full_batch(all_cases, 1, run, None, None, None, **options)
    assert again["run_progress"]["new_requests"] == 0 and calls == []
    assert is_manual_http_400_retry(failed)


def test_manual_validation_cli_flag_is_only_for_groq_resume(monkeypatch):
    from scripts.experiments import run_meeting_full_generation as cli
    monkeypatch.setattr(cli, "load_project_env", lambda: None)
    with pytest.raises(ValueError, match="chỉ dùng với Groq resume"):
        cli.main(["preflight", "--run-id", cli.GROQ_RUN_ID,
                  "--manual-validation-pairs", "hybrid/mf-112"])


def test_full_run_rejects_old_provider_before_reading_artifacts(monkeypatch):
    from scripts.experiments import run_meeting_full_generation as cli
    monkeypatch.setenv("SUPPORTRAG_LLM_PROVIDER", "gemini")
    with pytest.raises(ValueError, match="chỉ hỗ trợ groq"):
        cli.main(["preflight", "--run-id", cli.GROQ_RUN_ID])


def test_http_400_diagnostic_requires_one_request(monkeypatch):
    from scripts.experiments import run_meeting_full_generation as cli
    monkeypatch.setattr(cli, "load_project_env", lambda: None)
    with pytest.raises(ValueError, match="max-requests 1"):
        cli.main(["resume", "--run-id", cli.GROQ_RUN_ID,
                  "--manual-http-400-pair", "reranker/mf-082",
                  "--max-requests", "2"])


def test_recovery_policy_is_append_only_and_checks_manifest_hash(tmp_path: Path):
    run = recovery_store(tmp_path)
    original_manifest = (run.directory / "manifest.json").read_bytes()
    policy = prepare_recovery_policy(run.directory, run.manifest,
                                     attempts=125, completed=50, approved_judgments=17)
    path = policy_path(run.directory, POLICY_ID)
    original_policy = path.read_bytes()
    assert policy["version"] == 2
    assert policy["manifest_sha256"] == hashlib.sha256(original_manifest).hexdigest()
    assert policy["generation"]["timeout_seconds"] == 30
    assert policy["execution"]["max_total_attempts"] == 750
    assert len(policy_sha256(run.directory, POLICY_ID)) == 64
    assert prepare_recovery_policy(run.directory, run.manifest,
                                   attempts=200, completed=70, approved_judgments=30) == policy
    assert path.read_bytes() == original_policy
    assert (run.directory / "manifest.json").read_bytes() == original_manifest
    (run.directory / "manifest.json").write_text(
        json.dumps(run.manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="policy"):
        load_recovery_policy(run.directory, run.manifest)


def test_recovery_attempt_tracks_policy_without_changing_old_rows_or_judgments(
        tmp_path: Path, monkeypatch):
    run = recovery_store(tmp_path)
    all_cases = cases()
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(all_cases[0], "hybrid"), "hybrid", "mf-001", 1, 1)
    old_marker = run._paths("hybrid", "mf-001", 1)[0].read_bytes()
    old_result = run._paths("hybrid", "mf-001", 1)[1].read_bytes()
    judgment = run.directory / "judgments/hybrid/mf-001/01.json"
    judgment.parent.mkdir(parents=True)
    judgment.write_text('{"review_status":"approved"}', encoding="utf-8")
    judgment_bytes = judgment.read_bytes()
    policy = prepare_recovery_policy(run.directory, run.manifest,
                                     attempts=1, completed=1, approved_judgments=1)
    with pytest.raises(ValueError, match="policy"):
        run.reserve("reranker", "mf-001", 1, 1001.0)
    monkeypatch.setattr(full_run, "run_meeting_answer_case", lambda case, method, *_: row(case, method))
    summary = run_full_batch(all_cases, 1, run, None, None, None, max_requests=1,
                             max_total_attempts=750, requests_per_minute=5,
                             requests_per_day=400, policy=policy)
    marker, result = run.history("reranker", "mf-001")[0]
    assert marker["policy_id"] == POLICY_ID
    assert marker["policy_sha256"] == policy_sha256(run.directory, POLICY_ID)
    assert marker["effective_generation"]["timeout_seconds"] == 30
    assert result["execution"]["effective_timeout_seconds"] == 30
    assert summary["by_policy"]["manifest_v1"]["latest_pairs"] == 1
    assert summary["by_policy"][POLICY_ID]["latest_pairs"] == 1
    assert "latency_policy_note" in summary
    assert run._paths("hybrid", "mf-001", 1)[0].read_bytes() == old_marker
    assert run._paths("hybrid", "mf-001", 1)[1].read_bytes() == old_result
    assert judgment.read_bytes() == judgment_bytes
    marker_path = run._paths("reranker", "mf-001", 1)[0]
    tampered = json.loads(marker_path.read_text(encoding="utf-8"))
    tampered["effective_generation"]["timeout_seconds"] = 60
    marker_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="policy"):
        run.history("reranker", "mf-001")


def test_recovery_policy_rejects_limit_drift_and_modified_policy(tmp_path: Path):
    run = recovery_store(tmp_path)
    policy = prepare_recovery_policy(run.directory, run.manifest,
                                     attempts=0, completed=0, approved_judgments=0)
    with pytest.raises(ValueError, match="policy"):
        run_full_batch(cases(), 1, run, None, None, None, max_requests=1,
                       max_total_attempts=360, requests_per_minute=5,
                       requests_per_day=400, policy=policy)
    path = policy_path(run.directory, POLICY_ID)
    changed = dict(policy)
    changed["generation"] = {**policy["generation"], "timeout_seconds": 60}
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="policy"):
        load_recovery_policy(run.directory, run.manifest)


def test_recovery_activation_checks_approved_judgments(tmp_path: Path):
    run = recovery_store(tmp_path)
    item = cases()[0]
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(item, "hybrid"), "hybrid", "mf-001", 1, 1)
    judgment = run.directory / "judgments/hybrid/mf-001/01.json"
    judgment.parent.mkdir(parents=True)
    judgment.write_text("{}", encoding="utf-8")
    prepare_recovery_policy(run.directory, run.manifest,
                            attempts=1, completed=1, approved_judgments=1)
    assert run.inspect(cases())["completed"] == 1
    judgment.unlink()
    with pytest.raises(ValueError, match="mốc kích hoạt"):
        run.inspect(cases())


def test_recovery_retry_keeps_failed_attempt_and_records_new_timeout(
        tmp_path: Path, monkeypatch):
    run = recovery_store(tmp_path)
    item = cases()[0]
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(item, "hybrid", status="generation_error", code=503),
             "hybrid", "mf-001", 1, 1)
    old_bytes = run._paths("hybrid", "mf-001", 1)[1].read_bytes()
    policy = prepare_recovery_policy(run.directory, run.manifest,
                                     attempts=1, completed=0, approved_judgments=0)
    calls = []
    monkeypatch.setattr(full_run, "run_meeting_answer_case",
                        lambda case, method, *_: calls.append((case["query_id"], method)) or row(case, method))
    summary = run_full_batch(cases(), 1, run, None, None, None,
                             max_requests=1, max_total_attempts=750,
                             requests_per_minute=5, requests_per_day=400,
                             retry_errors=True, policy=policy,
                             clock=lambda: 1005.0)
    assert calls == [("mf-001", "hybrid")]
    assert summary["run_progress"]["attempts"] == 2
    assert summary["run_progress"]["completed"] == 1
    assert run._paths("hybrid", "mf-001", 1)[1].read_bytes() == old_bytes
    marker, result = run.history("hybrid", "mf-001")[1]
    assert marker["attempt"] == 2 and marker["policy_id"] == POLICY_ID
    assert result["execution"]["effective_timeout_seconds"] == 30


def test_invalid_generation_response_is_listed_but_not_retried(tmp_path: Path):
    run = recovery_store(tmp_path)
    item = cases()[0]
    invalid = row(item, "hybrid", status="generation_error")
    invalid["error"] = {"stage": "generation_error", "type": "InvalidLLMResponse"}
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(invalid, "hybrid", "mf-001", 1, 1)
    summary = full_run.summarize_full_run(cases(), run)
    assert summary["error_breakdown"]["hybrid"][
        "generation_error:InvalidLLMResponse:http_none"] == {
            "count": 1, "query_ids": ["mf-001"]}
    assert summary["run_progress"]["retryable_pairs"] == 0


def test_fixed_batches_have_150_unique_cases():
    all_cases = cases()
    assert [item["query_id"] for i in range(1, 16) for item in select_full_batch(all_cases, i)] == [
        item["query_id"] for item in all_cases]
    with pytest.raises(ValueError):
        select_full_batch(all_cases, 16)


def test_cli_requires_explicit_daily_quota_for_new_live_run(tmp_path: Path, monkeypatch):
    from scripts.experiments import run_meeting_full_generation as cli
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="requests-per-day"):
        cli.main(["run-batch", "--run-id", cli.GROQ_RUN_ID, "--batch-id", "1",
                  "--output-dir", str(tmp_path / "data/experiments/results"),
                  "--tokens-per-minute", "8000", "--tokens-per-day", "200000"])


def test_groq_run_preflight_is_separate_and_keeps_generation_settings(tmp_path, monkeypatch):
    from scripts.experiments import run_meeting_full_generation as cli
    output = tmp_path / "data/experiments/results/meeting_full_answer_full"
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "load_project_env", lambda: None)
    monkeypatch.setattr(cli, "load_validated_meeting_inputs",
                        lambda _args: (object(), cases(), "synthetic-fixed"))
    monkeypatch.setattr(cli, "_preflight_local", lambda *_: (228, 384))
    monkeypatch.setattr(cli, "build_meeting_manifest", lambda _a, digest, kind, model, timeout: {
        "model_name": model, "fixture_sha256": digest, "generation": {
            "temperature": 0, "max_output_tokens": 512, "timeout_seconds": timeout}})
    monkeypatch.setenv("SUPPORTRAG_GROQ_MODEL", "openai/gpt-oss-20b")
    assert cli.main(["preflight", "--run-id", cli.GROQ_RUN_ID, "--output-dir", str(output),
                     "--tokens-per-minute", "8000", "--tokens-per-day", "200000"]) == 0
    assert not (output / cli.GROQ_RUN_ID).exists()
    monkeypatch.setenv("SUPPORTRAG_GROQ_MODEL", "wrong-model")
    with pytest.raises(ValueError, match="Model khác"):
        cli.main(["preflight", "--run-id", cli.GROQ_RUN_ID, "--output-dir", str(output)])


def test_token_limits_wait_and_daily_cap_do_not_create_extra_attempt(tmp_path, monkeypatch):
    run = store(tmp_path)
    monkeypatch.setattr(full_run, "run_meeting_answer_case",
                        lambda case, method, *_: row(case, method))
    now = [1000.0]
    def sleeper(delay):
        now[0] += delay
    kwargs = dict(max_requests=2, max_total_attempts=300, requests_per_minute=60,
                  requests_per_day=400, tokens_per_minute=4000, tokens_per_day=4000,
                  estimated_tokens_per_request=4000, clock=lambda: now[0], sleeper=sleeper)
    result = run_full_batch(cases(), 1, run, None, None, None, **kwargs)
    assert result["run_progress"]["new_requests"] == 1
    assert result["run_progress"]["stop_reason"] == "daily_token_cap"
    assert run.inspect(cases())["attempts"] == 1
    kwargs["tokens_per_day"] = 8000
    result = run_full_batch(cases(), 1, run, None, None, None, **kwargs)
    assert result["run_progress"]["new_requests"] == 1
    assert now[0] == 1060.0


def test_completed_usage_replaces_token_reservation_after_resume(tmp_path, monkeypatch):
    run = store(tmp_path)
    manifest_before = (run.directory / "manifest.json").read_bytes()
    calls = []
    def fake(case, method, *_):
        calls.append((case["query_id"], method))
        result = row(case, method)
        result["usage"] = {"input_tokens": 2200, "output_tokens": 300}
        return result
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    kwargs = dict(max_requests=1, max_total_attempts=300, requests_per_minute=60,
                  requests_per_day=400, tokens_per_minute=10000,
                  tokens_per_day=6500, estimated_tokens_per_request=4000,
                  clock=lambda: 1000.0)
    first = run_full_batch(cases(), 1, run, None, None, None, **kwargs)
    assert first["run_progress"]["new_requests"] == 1
    # Lần chạy mới đọc usage 2500 từ result bất biến, cộng reservation 4000.
    second = run_full_batch(cases(), 1, run, None, None, None, **kwargs)
    assert second["run_progress"]["new_requests"] == 1
    assert calls == [("mf-001", "hybrid"), ("mf-001", "reranker")]
    assert (run.directory / "manifest.json").read_bytes() == manifest_before
    assert run.history("hybrid", "mf-001")[0][1]["usage"]["input_tokens"] == 2200


def test_retry_after_stops_new_requests_until_cooldown(tmp_path):
    run = store(tmp_path)
    item = cases()[0]
    failed = row(item, "hybrid", status="generation_error", code=429)
    failed["error"]["retry_after_seconds"] = 120
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(failed, "hybrid", "mf-001", 1, 1)
    result = run_full_batch(cases(), 1, run, None, None, None,
                            max_requests=1, max_total_attempts=300,
                            requests_per_minute=60, requests_per_day=400,
                            clock=lambda: 1010.0)
    assert result["run_progress"]["stop_reason"] == "http_429_retry_after"
    assert result["run_progress"]["new_requests"] == 0
    assert full_run.retry_delay_seconds(failed, 1) >= 120


def test_run_lock_rejects_parallel_writer(tmp_path: Path):
    with exclusive_run_lock(tmp_path / "run"):
        with pytest.raises(RuntimeError, match="song song"):
            with exclusive_run_lock(tmp_path / "run"):
                pass


def test_rate_limit_includes_previous_batch_markers():
    now = [1000.0]
    delays = []
    def sleeper(delay: float) -> None:
        delays.append(delay)
        now[0] += delay
    slot = wait_for_rate_slot([999.0, 1000.0], 2, clock=lambda: now[0], sleeper=sleeper)
    assert delays == [59.0] and slot == 1059.0


def test_batch_cap_resume_and_attempt_history(tmp_path: Path, monkeypatch):
    all_cases = cases()
    run = store(tmp_path)
    calls = []
    monkeypatch.setattr(full_run, "run_meeting_answer_case",
                        lambda case, method, *_: calls.append((case["query_id"], method)) or row(case, method))
    now = [1000.0]
    def sleeper(delay: float) -> None:
        now[0] += delay
    kwargs = dict(max_requests=2, max_total_attempts=300, requests_per_minute=1,
                  requests_per_day=20,
                  clock=lambda: now[0], sleeper=sleeper)
    result = run_full_batch(all_cases, 1, run, None, None, None, **kwargs)
    assert calls == [("mf-001", "hybrid"), ("mf-001", "reranker")]
    assert result["run_progress"]["attempts"] == 2
    assert result["hybrid"]["planned"] == result["reranker"]["planned"] == 150
    assert now[0] == 1060.0
    saved = run.directory / "attempt_results/hybrid/mf-001/01.json"
    before = saved.read_bytes()
    result = run_full_batch(all_cases, 1, run, None, None, None, **kwargs)
    assert saved.read_bytes() == before and result["run_progress"]["new_requests"] == 2
    assert calls[-2:] == [("mf-002", "hybrid"), ("mf-002", "reranker")]


@pytest.mark.parametrize("code,delay", [(503, 5), (429, 60)])
def test_transient_retry_requires_opt_in_and_backoff(tmp_path: Path, monkeypatch, code, delay):
    all_cases = cases()
    run = store(tmp_path)
    calls = []
    def fake(case, method, *_):
        calls.append(method)
        return row(case, method, status="generation_error", code=code) if len(calls) == 1 else row(case, method)
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    now = [1000.0]
    kwargs = dict(max_requests=1, max_total_attempts=300, requests_per_minute=60,
                  requests_per_day=20,
                  clock=lambda: now[0], sleeper=lambda _: None)
    run_full_batch(all_cases, 1, run, None, None, None, **kwargs)
    next_run = run_full_batch(all_cases, 1, run, None, None, None, **kwargs)
    # HTTP 429 chặn cả cặp kế tiếp cho đến hết Retry-After.
    assert next_run["run_progress"]["new_requests"] == (0 if code == 429 else 1)
    assert len(run.history("hybrid", "mf-001")) == 1
    after_opt_in = run_full_batch(all_cases, 1, run, None, None, None, retry_errors=True, **kwargs)
    assert after_opt_in["run_progress"]["new_requests"] == (0 if code == 429 else 1)
    assert len(run.history("hybrid", "mf-001")) == 1
    now[0] += delay + 1
    run_full_batch(all_cases, 1, run, None, None, None, retry_errors=True, **kwargs)
    assert len(run.history("hybrid", "mf-001")) == 2
    assert run.history("hybrid", "mf-001")[0][1]["error"]["http_status"] == code
    assert run.history("hybrid", "mf-001")[1][1]["status"] == "completed"


def test_citation_and_nontransient_errors_never_retry():
    assert not is_retryable({"status": "citation_error", "error": {"type": "InvalidLLMResponse"}})
    assert not is_retryable({"status": "generation_error", "error": {"type": "LLMUnavailable",
                                                                     "http_status": 404}})
    assert is_retryable({"status": "generation_error", "error": {"type": "LLMTimeout"}})


@pytest.mark.parametrize("code,expected_calls,reason", [
    (429, 1, "http_429_quota"), (503, 2, "service_unavailable_twice"),
])
def test_quota_or_consecutive_service_errors_stop_batch(tmp_path: Path, monkeypatch,
                                                       code, expected_calls, reason):
    run = store(tmp_path)
    calls = []
    def fake(case, method, *_):
        calls.append((case["query_id"], method))
        return row(case, method, status="generation_error", code=code)
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    summary = run_full_batch(cases(), 1, run, None, None, None,
                             max_requests=20, max_total_attempts=300,
                             requests_per_minute=60, requests_per_day=20,
                             clock=lambda: 1000.0)
    assert len(calls) == expected_calls
    assert summary["run_progress"]["stop_reason"] == reason
    assert summary["run_progress"]["attempts"] == expected_calls


def test_resume_skips_saved_pairs_and_requires_pending_first(tmp_path: Path, monkeypatch):
    run = store(tmp_path)
    all_cases = cases()
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(all_cases[0], "hybrid", status="generation_error", code=503),
             "hybrid", "mf-001", 1, 1)
    calls = []
    monkeypatch.setattr(full_run, "run_meeting_answer_case",
                        lambda case, method, *_: calls.append((case["query_id"], method)) or row(case, method))
    kwargs = dict(max_requests=2, max_total_attempts=300,
                  requests_per_minute=60, requests_per_day=400)
    with pytest.raises(ValueError, match="chưa thử"):
        run_full_remaining(all_cases, run, None, None, None, retry_errors=True, **kwargs)
    summary = run_full_remaining(all_cases, run, None, None, None, **kwargs)
    assert calls == [("mf-001", "reranker"), ("mf-002", "hybrid")]
    assert summary["run_progress"]["new_requests"] == 2
    assert len(run.history("hybrid", "mf-001")) == 1


def test_resume_stops_on_service_errors_across_batches(tmp_path: Path, monkeypatch):
    run = store(tmp_path)
    all_cases = cases()
    for item in all_cases[:10]:
        for method in ("hybrid", "reranker"):
            if item["query_id"] == "mf-010" and method == "reranker":
                continue
            run.reserve(method, item["query_id"], 1, 1000.0)
            run.save(row(item, method), method, item["query_id"], 1, 1)
    calls = []
    def fail(case, method, *_):
        calls.append((case["query_id"], method))
        return row(case, method, status="generation_error",
                   code=504 if len(calls) == 1 else 503)
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fail)
    progress = []
    summary = run_full_remaining(all_cases, run, None, None, None,
                                 max_requests=10, max_total_attempts=300,
                                 requests_per_minute=60, requests_per_day=400,
                                 on_batch=lambda batch_id, value: progress.append(
                                     (batch_id, value["run_progress"]["new_requests"])))
    assert calls == [("mf-010", "reranker"), ("mf-011", "hybrid")]
    assert progress == [(1, 1), (2, 1)]
    assert summary["run_progress"]["stop_reason"] == "service_unavailable_twice"
    assert summary["run_progress"]["new_requests"] == 2


def test_daily_cap_stops_before_another_request(tmp_path: Path, monkeypatch):
    run = store(tmp_path)
    calls = []
    monkeypatch.setattr(full_run, "run_meeting_answer_case",
                        lambda case, method, *_: calls.append(method) or row(case, method))
    kwargs = dict(max_requests=20, max_total_attempts=300, requests_per_minute=60,
                  requests_per_day=1, clock=lambda: 1000.0)
    summary = run_full_batch(cases(), 1, run, None, None, None, **kwargs)
    assert summary["run_progress"]["stop_reason"] == "daily_request_cap"
    assert len(calls) == 1
    summary = run_full_batch(cases(), 1, run, None, None, None, **kwargs)
    assert summary["run_progress"]["new_requests"] == 0
    assert len(calls) == 1


def test_retry_stops_after_three_attempts_and_preserves_history(tmp_path: Path, monkeypatch):
    run = store(tmp_path)
    all_cases = cases()
    calls = []
    def fake(case, method, *_):
        calls.append((case["query_id"], method))
        return row(case, method, status="generation_error", code=503)
    monkeypatch.setattr(full_run, "run_meeting_answer_case", fake)
    now = [1000.0]
    kwargs = dict(max_requests=1, max_total_attempts=300, requests_per_minute=60,
                  requests_per_day=20, clock=lambda: now[0])
    run_full_batch(all_cases, 1, run, None, None, None, **kwargs)
    for elapsed in (5, 10):
        now[0] += elapsed
        run_full_batch(all_cases, 1, run, None, None, None, retry_errors=True, **kwargs)
    assert len(run.history("hybrid", "mf-001")) == 3
    before = [path.read_bytes() for path in sorted(
        (run.directory / "attempt_results/hybrid/mf-001").glob("*.json"))]
    now[0] += 3600
    run_full_batch(all_cases, 1, run, None, None, None, retry_errors=True, **kwargs)
    assert len(run.history("hybrid", "mf-001")) == 3
    assert before == [path.read_bytes() for path in sorted(
        (run.directory / "attempt_results/hybrid/mf-001").glob("*.json"))]


def test_orphan_marker_blocks_resume(tmp_path: Path):
    run = store(tmp_path)
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    with pytest.raises(RuntimeError, match="chưa rõ kết quả"):
        run.inspect(cases())


def test_unknown_pair_files_block_global_attempt_count(tmp_path: Path):
    run = store(tmp_path)
    extra = run.directory / "attempts/hybrid/mf-999/01.json"
    extra.parent.mkdir(parents=True)
    extra.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="ngoài danh sách"):
        run.inspect(cases())


def test_review_export_import_and_immutable_approval(tmp_path: Path):
    run = store(tmp_path)
    item = cases()[0]
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(item, "hybrid"), "hybrid", "mf-001", 1, 1)
    index, scores_path = export_review_batch(cases(), 1, run)
    assert index.exists() and len(list(index.parent.glob("mf-*.md"))) == 10
    assert "Actual Prompt Context" in (index.parent / "mf-001.md").read_text()
    payload = json.loads(scores_path.read_text())
    assert payload["cases"][0]["methods"]["reranker"]["result"]["status"] == "pending"
    assert payload["cases"][0]["methods"]["hybrid"]["scores"]["review_status"] == "not_evaluated"
    scores = payload["cases"][0]["methods"]["hybrid"]["scores"]
    scores.update({"review_status": "approved", "reviewer_id": "reviewer1",
                   "answer_correctness": 2, "faithfulness_supported": 1,
                   "faithfulness_claims": 1, "citation_support_supported": 1,
                   "citation_support_claims": 1, "refusal_behavior": "not_applicable",
                   "error_category": "none"})
    scores_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert import_review_batch(scores_path, cases(), run) == 1
    assert summarize_manual_full(cases(), run)["hybrid"]["overall"]["approved"] == 1
    assert import_review_batch(scores_path, cases(), run) == 0
    scores["answer_correctness"] = 1
    scores_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(FileExistsError):
        import_review_batch(scores_path, cases(), run)
    payload["cases"][0]["ground_truth"]["question"] = "Đã sửa"
    scores_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="khác fixture"):
        import_review_batch(scores_path, cases(), run)


def test_cohort_review_batches_follow_frozen_ids_and_import_last_five(tmp_path: Path):
    run = store(tmp_path)
    all_cases = cases()
    excluded = {"mf-082", "mf-106", "mf-112", "mf-138", "mf-149"}
    cohort_ids = [case["query_id"] for case in all_cases
                  if case["query_id"] not in excluded]
    index9, scores9 = export_review_batch(
        all_cases, 9, run, cohort_query_ids=cohort_ids, cohort_id="quality_145_v1")
    ids9 = [case["ground_truth"]["query_id"] for case in
            json.loads(scores9.read_text())["cases"]]
    assert ids9 == ["mf-081", *[f"mf-{n:03d}" for n in range(83, 92)]]
    assert "mf-082" not in (index9.parent / "batch_09_combined.md").read_text()

    item = all_cases[-1]
    run.reserve("hybrid", "mf-150", 15, 1000.0)
    run.save(row(item, "hybrid"), "hybrid", "mf-150", 1, 15)
    index15, scores15 = export_review_batch(
        all_cases, 15, run, cohort_query_ids=cohort_ids, cohort_id="quality_145_v1")
    payload = json.loads(scores15.read_text())
    assert [case["ground_truth"]["query_id"] for case in payload["cases"]] == [
        "mf-145", "mf-146", "mf-147", "mf-148", "mf-150"]
    assert len(list(index15.parent.glob("mf-*.md"))) == 5
    scores = payload["cases"][-1]["methods"]["hybrid"]["scores"]
    scores.update({"review_status": "approved", "reviewer_id": "reviewer1",
                   "answer_correctness": 2, "faithfulness_supported": 1,
                   "faithfulness_claims": 1, "citation_support_supported": 1,
                   "citation_support_claims": 1, "refusal_behavior": "not_applicable",
                   "error_category": "none"})
    approved = index15.parent / "scores_approved.json"
    approved.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    assert import_review_batch(approved, all_cases, run,
                               cohort_query_ids=cohort_ids) == 1
    assert import_review_batch(approved, all_cases, run,
                               cohort_query_ids=cohort_ids) == 0
    with pytest.raises(ValueError, match="khác fixture"):
        import_review_batch(approved, all_cases, run)


def test_invalid_scores_rejected_without_writing(tmp_path: Path):
    run = store(tmp_path)
    item = cases()[0]
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(item, "hybrid"), "hybrid", "mf-001", 1, 1)
    payload = review_batch_payload(cases(), 1, run)
    scores = payload["cases"][0]["methods"]["hybrid"]["scores"]
    scores.update({"review_status": "approved", "reviewer_id": "reviewer1",
                   "answer_correctness": 3, "refusal_behavior": "not_applicable",
                   "error_category": "none"})
    path = run.directory / "review_exports/edited/scores.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="Answer Correctness"):
        import_review_batch(path, cases(), run)
    assert not (run.directory / "judgments/hybrid/mf-001/01.json").exists()


def test_error_review_is_separate_from_semantic_score(tmp_path: Path):
    run = store(tmp_path)
    item = cases()[0]
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(row(item, "hybrid", status="citation_error"), "hybrid", "mf-001", 1, 1)
    payload = review_batch_payload(cases(), 1, run)
    scores = payload["cases"][0]["methods"]["hybrid"]["scores"]
    scores.update({"review_status": "approved", "reviewer_id": "reviewer1",
                   "error_category": "citation_validation_error"})
    path = run.directory / "review_exports/edited/scores.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert import_review_batch(path, cases(), run) == 1
    summary = summarize_manual_full(cases(), run)["hybrid"]["overall"]
    assert summary["execution_errors"] == 1
    assert summary["approved"] == 1
    assert summary["answer_correctness"] is None
    old_judgment = run.directory / "judgments/hybrid/mf-001/01.json"
    old_bytes = old_judgment.read_bytes()
    run.reserve("hybrid", "mf-001", 1, 1100.0)
    run.save(row(item, "hybrid"), "hybrid", "mf-001", 2, 1)
    new_payload = review_batch_payload(cases(), 1, run)
    new_scores = new_payload["cases"][0]["methods"]["hybrid"]["scores"]
    new_scores.update({"review_status": "approved", "reviewer_id": "reviewer2",
                       "answer_correctness": 2, "faithfulness_supported": 1,
                       "faithfulness_claims": 1, "citation_support_supported": 1,
                       "citation_support_claims": 1, "refusal_behavior": "not_applicable",
                       "error_category": "none"})
    path.write_text(json.dumps(new_payload), encoding="utf-8")
    assert import_review_batch(path, cases(), run) == 1
    assert old_judgment.read_bytes() == old_bytes
    assert (run.directory / "judgments/hybrid/mf-001/02.json").exists()


def test_refusal_scores_must_match_answerability_and_response(tmp_path: Path):
    run = store(tmp_path)
    all_cases = cases()
    all_cases[0]["answerable"] = False
    all_cases[0]["reference_answer"] = None
    all_cases[0]["required_facts"] = []
    item = all_cases[0]
    response = row(item, "hybrid")
    response["answerable"] = False
    response["insufficient_information"] = True
    response["generated_answer"] = "Không đủ thông tin."
    response["cited_chunk_ids"] = []
    run.reserve("hybrid", "mf-001", 1, 1000.0)
    run.save(response, "hybrid", "mf-001", 1, 1)
    payload = review_batch_payload(all_cases, 1, run)
    scores = payload["cases"][0]["methods"]["hybrid"]["scores"]
    scores.update({"review_status": "approved", "reviewer_id": "reviewer1",
                   "refusal_behavior": "wrong_refusal", "error_category": "none"})
    path = run.directory / "review_exports/edited/scores.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="Refusal behavior"):
        import_review_batch(path, all_cases, run)
    scores["refusal_behavior"] = "correct_refusal"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert import_review_batch(path, all_cases, run) == 1
    assert summarize_manual_full(all_cases, run)["hybrid"]["overall"]["manual_refusal_behavior"]["correct_refusal"] == 1
