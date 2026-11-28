"""M8.4c.2c: full Generation evaluation theo batch và phiếu chấm thủ công."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from uuid import uuid4
from pathlib import Path
from typing import Sequence

for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
    os.environ[name] = "1"
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from support_rag.evaluation.answer.meeting_setup import (  # noqa: E402
    _preflight_local, build_meeting_manifest, load_validated_meeting_inputs,
)
from support_rag.core.config import OnlineSettings, load_project_env  # noqa: E402
from support_rag.core.io import sha256_file, write_json_atomic  # noqa: E402
from support_rag.evaluation.answer.full_run import (  # noqa: E402
    ExecutionTokenBudget, FullMeetingRunStore, exclusive_run_lock, is_manual_http_400_retry,
    is_manual_validation_retry, is_retryable,
    run_full_batch, run_full_remaining,
    summarize_full_run,
)
from support_rag.evaluation.answer.manual_review import (  # noqa: E402
    export_review_batch, import_review_batch, summarize_manual_full,
)
from support_rag.evaluation.answer.quality_cohort import COHORT_ID, EXCLUDED_QUERY_IDS  # noqa: E402
from support_rag.evaluation.answer.meeting_runner import METHODS, PromptCapture, SearchCapture  # noqa: E402
from support_rag.evaluation.answer.recovery_policy import (  # noqa: E402
    POLICY_ID, load_recovery_policy, policy_path, policy_sha256,
    prepare_recovery_policy,
    groq_budget_path, groq_budget_sha256,
    load_groq_budget_policy, prepare_groq_budget_policy,
    TRANSPORT_RECOVERY_PAIRS, load_transport_recovery_policy,
    prepare_transport_recovery_policy, transport_recovery_path, transport_recovery_sha256,
)
from support_rag.generation.groq_client import BASE_URL as GROQ_BASE_URL, MODEL_ID as GROQ_MODEL_ID, GroqClient  # noqa: E402
from support_rag.services.answer import KnowledgeBaseAnswerService  # noqa: E402
from support_rag.services.resources import load_knowledge_base_service  # noqa: E402


GROQ_RUN_ID = "full_v3_groq20b"
GROQ_MAX_TOTAL_ATTEMPTS = 900
DEFAULT_OUTPUT = ROOT / "data/experiments/results/meeting_full_answer_full"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("preflight", "prepare-recovery", "prepare-groq-budget", "prepare-transport-recovery", "run-batch", "resume", "export-review",
                                            "import-scores", "summary"))
    parser.add_argument("--run-id", required=True, help="Run Groq cố định: full_v3_groq20b.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--batch-id", type=int, help="1..15 cho run-batch/export-review.")
    parser.add_argument("--scores-file", type=Path, help="scores.json đã điền để import.")
    parser.add_argument("--cohort-id", choices=(COHORT_ID,),
                        help="Xuất/nhập batch theo thứ tự 145 câu của cohort đã đóng băng.")
    parser.add_argument("--max-requests", type=int, default=20,
                        help="Giới hạn HTTP attempts/lượt: run-batch 1..20, resume 1..300.")
    parser.add_argument("--max-total-attempts", type=int,
                        help="Cap manifest gốc; recovery policy đặt cap hiệu lực, không sửa manifest.")
    parser.add_argument("--requests-per-minute", type=int,
                        help="Giới hạn tự chọn không vượt quota thực tế của project.")
    parser.add_argument("--requests-per-day", type=int,
                        help="Giới hạn rolling 24h của project; bắt buộc khi run-batch.")
    parser.add_argument("--tokens-per-minute", type=int,
                        help="TPM của Groq theo Limits của project; bắt buộc cho run v3 live.")
    parser.add_argument("--tokens-per-day", type=int,
                        help="TPD gốc trong manifest; run đã kích hoạt Groq policy dùng TPD hiệu lực từ policy.")
    parser.add_argument("--provider-tokens-per-day", type=int,
                        help="TPD mới đã xác nhận trong Groq Console; chỉ dùng với prepare-groq-budget.")
    parser.add_argument("--estimated-tokens-per-request", type=int,
                        help="Token reservation bảo thủ cho prompt + tối đa 512 output tokens.")
    parser.add_argument("--retry-errors", action="store_true",
                        help="Retry lỗi tạm thời; resume yêu cầu đã thử đủ 300 cặp.")
    parser.add_argument("--manual-validation-pairs", nargs="+", metavar="METHOD/QUERY_ID",
                        help="Chỉ retry thủ công các cặp InvalidLLMResponse đã lưu; không sửa validation.")
    parser.add_argument("--manual-http-400-pair", metavar="METHOD/QUERY_ID",
                        help="Một lượt chẩn đoán HTTP 400 đã lưu; chỉ ghi nhãn lỗi an toàn.")
    parser.add_argument("--transport-recovery-pairs", nargs="+", metavar="METHOD/QUERY_ID",
                        help="Retry lỗi transport cho bốn cặp được khóa trong policy riêng.")
    parser.add_argument("--project-alias",
                        help="Tên không nhạy cảm để phân biệt project; không ghi API key.")
    parser.add_argument("--policy-id", choices=(POLICY_ID,),
                        help="Policy bất biến cho attempts mới; bắt buộc sau prepare-recovery.")
    parser.add_argument("--kb-root", type=Path, default=ROOT / "data/runtime/knowledge_bases")
    parser.add_argument("--cache-root", type=Path, default=ROOT / "data/runtime/cache/knowledge_bases")
    parser.add_argument("--model-dir", type=Path, default=OnlineSettings().dense_model_dir)
    parser.add_argument("--reranker-dir", type=Path, default=OnlineSettings().reranker_model_dir)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--torch-threads", type=int, default=4)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.run_id != GROQ_RUN_ID:
        raise ValueError("Runner hiện chỉ hỗ trợ full_v3_groq20b; run Gemini lịch sử đã được archive.")
    load_project_env()
    if os.environ.get("SUPPORTRAG_LLM_PROVIDER", "groq") != "groq":
        raise ValueError("SUPPORTRAG_LLM_PROVIDER chỉ hỗ trợ groq.")
    directory = (args.output_dir.expanduser().resolve() / args.run_id)
    if not directory.is_relative_to(ROOT / "data/experiments/results"):
        raise ValueError("Run phải nằm trong data/experiments/results/ được Git ignore.")
    if directory.is_relative_to(ROOT / "data/experiments/results/meeting_full_answer/live"):
        raise ValueError("Không được ghi đè pilot cũ.")
    saved_path = directory / "manifest.json"
    saved = json.loads(saved_path.read_text(encoding="utf-8")) if saved_path.is_file() else {}
    execution = saved.get("execution", {})
    expected_model = GROQ_MODEL_ID
    base_timeout = 30
    if args.max_total_attempts is None:
        args.max_total_attempts = execution.get("max_total_attempts", GROQ_MAX_TOTAL_ATTEMPTS)
    if args.requests_per_minute is None:
        args.requests_per_minute = execution.get("requests_per_minute", 2)
    if args.requests_per_day is None:
        args.requests_per_day = execution.get("requests_per_day")
    if args.tokens_per_minute is None:
        args.tokens_per_minute = execution.get("tokens_per_minute")
    if args.tokens_per_day is None:
        args.tokens_per_day = execution.get("tokens_per_day")
    if args.estimated_tokens_per_request is None:
        args.estimated_tokens_per_request = execution.get("estimated_tokens_per_request", 4000)
    if args.project_alias is None:
        args.project_alias = saved.get("project_alias", "default")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", args.project_alias):
        raise ValueError("project_alias không hợp lệ.")
    request_limit = 300 if args.command == "resume" else 20
    if (not 1 <= args.max_requests <= request_limit or not 300 <= args.max_total_attempts <= 900
            or not 1 <= args.requests_per_minute <= 60
            or (args.requests_per_day is not None and args.requests_per_day <= 0)
            or args.batch_size <= 0 or args.torch_threads <= 0):
        raise ValueError("Giới hạn batch/quota/threads không hợp lệ.")
    if (args.command in ("run-batch", "resume") and
            (args.tokens_per_minute is None or args.tokens_per_day is None)):
        raise ValueError("Groq live cần --tokens-per-minute và --tokens-per-day từ Limits của project.")
    if args.tokens_per_minute is not None and (
            args.estimated_tokens_per_request <= 0 or
            args.tokens_per_minute < args.estimated_tokens_per_request or
            args.tokens_per_day < args.estimated_tokens_per_request):
        raise ValueError("Token quota nhỏ hơn mức reservation của một request.")
    if args.command in ("run-batch", "resume") and args.requests_per_day is None:
        raise ValueError("Chạy live cần --requests-per-day theo quota project đã kiểm tra.")
    if args.command in ("run-batch", "export-review") and (args.batch_id is None or not 1 <= args.batch_id <= 15):
        raise ValueError("Cần --batch-id 1..15.")
    if args.command == "import-scores" and args.scores_file is None:
        raise ValueError("Cần --scores-file cho import-scores.")
    if args.command not in ("run-batch", "resume") and args.retry_errors:
        raise ValueError("--retry-errors chỉ áp dụng cho run-batch/resume.")
    if args.manual_validation_pairs and (args.command != "resume"
                                         or args.retry_errors or args.manual_http_400_pair):
        raise ValueError("--manual-validation-pairs chỉ dùng với Groq resume, tách khỏi --retry-errors.")
    if args.manual_http_400_pair and (args.command != "resume"
                                      or args.retry_errors or args.max_requests != 1):
        raise ValueError("--manual-http-400-pair cần Groq resume --max-requests 1 riêng biệt.")
    if args.transport_recovery_pairs and (args.command != "resume"
                                          or args.retry_errors or args.manual_validation_pairs
                                          or args.manual_http_400_pair):
        raise ValueError("--transport-recovery-pairs chỉ dùng với Groq resume riêng biệt.")
    if args.command == "resume" and args.batch_id is not None:
        raise ValueError("resume tự chọn batch; không truyền --batch-id.")
    if args.command == "prepare-groq-budget":
        if args.provider_tokens_per_day is None:
            raise ValueError("prepare-groq-budget cần full_v3 và --provider-tokens-per-day đã xác nhận.")
    elif args.provider_tokens_per_day is not None:
        raise ValueError("--provider-tokens-per-day chỉ dùng với prepare-groq-budget.")
    model_name = os.environ.get("SUPPORTRAG_GROQ_MODEL", expected_model)
    if model_name != expected_model:
        raise ValueError("Model khác model đã cố định cho run ID này.")
    kb, cases, digest = load_validated_meeting_inputs(args)
    # Dùng cùng cấu hình retrieval/generation với pilot, thêm giới hạn vận hành riêng.
    args.methods = list(METHODS)
    manifest = build_meeting_manifest(args, digest, "live", model_name, base_timeout)
    manifest["provider"] = "groq"
    manifest["provider_endpoint"] = GROQ_BASE_URL
    manifest["generation"].update({"reasoning_effort": "low", "include_reasoning": False,
                                   "response_format": "json_schema_strict"})
    manifest.update({
        "run_id": args.run_id, "scope": "full_150_by_2", "project_alias": args.project_alias,
        "execution": {"batch_questions": 10, "max_attempts_per_pair": 3,
                      "max_total_attempts": args.max_total_attempts,
                      "requests_per_minute": args.requests_per_minute,
                      "requests_per_day": args.requests_per_day,
                      "tokens_per_minute": args.tokens_per_minute,
                      "tokens_per_day": args.tokens_per_day,
                      "estimated_tokens_per_request": args.estimated_tokens_per_request},
    })
    store = FullMeetingRunStore(directory, manifest, create=False)
    state = store.inspect(cases)
    cohort_query_ids = None
    if args.cohort_id is not None:
        if args.command not in ("export-review", "import-scores"):
            raise ValueError("--cohort-id chỉ dùng với export-review/import-scores.")
        cohort_path = directory / "cohorts" / args.cohort_id / "manifest.json"
        cohort = json.loads(cohort_path.read_text(encoding="utf-8"))
        ids = cohort["cohort"]["query_ids"]
        sources = cohort["pair_sources"]
        if (cohort["cohort_id"] != args.cohort_id
                or cohort["source_run_id"] != args.run_id
                or cohort["source_manifest_sha256"] != sha256_file(saved_path)
                or cohort["fixture_sha256"] != manifest["fixture_sha256"]
                or len(ids) != 145 or len(set(ids)) != 145
                or ids != [case["query_id"] for case in cases
                           if case["query_id"] not in EXCLUDED_QUERY_IDS]
                or len(sources) != 290
                or {(item["query_id"], item["method"]) for item in sources} !=
                   {(query_id, method) for query_id in ids for method in METHODS}):
            raise ValueError("Cohort review không khớp manifest, fixture hoặc run.")
        for item in sources:
            result_path = directory / item["result_path"]
            history = store.history(item["method"], item["query_id"])
            if (not history or history[-1][0]["attempt"] != item["attempt"]
                    or history[-1][1]["status"] != "completed"
                    or sha256_file(result_path) != item["result_sha256"]):
                raise ValueError("Kết quả Generation khác cohort đã đóng băng.")
        cohort_query_ids = ids
    if state["attempts"] > args.max_total_attempts:
        raise ValueError("Run đã vượt giới hạn tổng attempts.")
    if args.command == "prepare-recovery":
        if args.policy_id is not None:
            raise ValueError("prepare-recovery tự tạo policy ID cố định; không truyền --policy-id.")
        with exclusive_run_lock(directory):
            state = FullMeetingRunStore(directory, manifest).inspect(cases)
            approved = len(list((directory / "judgments").rglob("*.json")))
            policy = prepare_recovery_policy(
                directory, manifest, attempts=state["attempts"],
                completed=state["completed"], approved_judgments=approved,
            )
        print(f"policy={policy_path(directory, POLICY_ID)} "
              f"sha256={policy_sha256(directory, POLICY_ID)} "
              f"activation_attempts={policy['activation']['attempts']} "
              f"timeout_s={policy['generation']['timeout_seconds']} "
              f"max_total_attempts={policy['execution']['max_total_attempts']}")
        return 0
    if args.command == "prepare-transport-recovery":
        with exclusive_run_lock(directory):
            state = FullMeetingRunStore(directory, manifest).inspect(cases)
            transport_policy = prepare_transport_recovery_policy(
                directory, manifest, attempts=state["attempts"], completed=state["completed"])
        print(f"policy={transport_recovery_path(directory)} "
              f"sha256={transport_recovery_sha256(directory)} "
              f"activation_attempts={transport_policy['activation']['attempts']} "
              f"pairs={len(transport_policy['pairs'])} "
              f"max_attempts_per_pair={transport_policy['max_attempts_per_pair']}")
        return 0
    if args.command == "prepare-groq-budget":
        with exclusive_run_lock(directory):
            state = FullMeetingRunStore(directory, manifest).inspect(cases)
            budget_policy = prepare_groq_budget_policy(
                directory, manifest, provider_tokens_per_day=args.provider_tokens_per_day,
                attempts=state["attempts"], completed=state["completed"])
        print(f"policy={groq_budget_path(directory)} sha256={groq_budget_sha256(directory)} "
              f"activation_attempts={budget_policy['activation']['attempts']} "
              f"execution_token_cap={budget_policy['max_tokens_per_execution']} "
              f"provider_tpd={budget_policy['provider_limits']['tokens_per_day']}")
        return 0
    policy = load_recovery_policy(directory, manifest, args.policy_id) if args.policy_id else None
    groq_budget_policy = (load_groq_budget_policy(directory, manifest)
                          if groq_budget_path(directory).is_file() else None)
    if groq_budget_policy is not None:
        # Manifest vẫn chứa giới hạn gốc; chỉ policy bất biến thay TPD hiệu lực.
        if args.tokens_per_day != execution["tokens_per_day"]:
            raise ValueError("Không truyền --tokens-per-day mới khi resume; dùng Groq budget policy.")
        effective_tokens_per_day = groq_budget_policy["provider_limits"]["tokens_per_day"]
    else:
        effective_tokens_per_day = args.tokens_per_day
    effective_timeout = policy["generation"]["timeout_seconds"] if policy else base_timeout
    effective_cap = policy["execution"]["max_total_attempts"] if policy else args.max_total_attempts
    if args.command in ("preflight", "run-batch", "resume"):
        requested_timeout = int(os.environ.get("SUPPORTRAG_GROQ_TIMEOUT_SECONDS", str(effective_timeout)))
        if requested_timeout != effective_timeout:
            raise ValueError("Timeout môi trường khác timeout của manifest/recovery policy.")
    if (args.command in ("run-batch", "resume") and policy is None
            and policy_path(directory, POLICY_ID).exists()):
        raise ValueError("Run đã kích hoạt recovery policy; cần --policy-id recovery_v2.")
    if args.command == "resume" and args.retry_errors and state["pending_pairs"]:
        raise ValueError("Cần hoàn tất cặp chưa thử trước khi bật --retry-errors.")
    manual_validation_pairs: frozenset[tuple[str, str]] = frozenset()
    manual_http_400_pairs: frozenset[tuple[str, str]] = frozenset()
    transport_recovery_pairs: frozenset[tuple[str, str]] = frozenset()
    transport_recovery_policy = None
    if args.manual_validation_pairs:
        if state["pending_pairs"]:
            raise ValueError("Cần hoàn tất cặp chưa thử trước khi retry validation thủ công.")
        requested = [tuple(value.split("/", 1)) for value in args.manual_validation_pairs]
        known = {case["query_id"] for case in cases}
        if (len(requested) != len(set(requested))
                or any(len(pair) != 2 or pair[0] not in METHODS or pair[1] not in known
                       for pair in requested)):
            raise ValueError("Danh sách METHOD/QUERY_ID trùng hoặc không thuộc run.")
        for method, query_id in requested:
            history = store.history(method, query_id)
            if (not history or (history[-1][1]["status"] != "completed" and
                    (len(history) >= manifest["execution"]["max_attempts_per_pair"]
                     or not is_manual_validation_retry(history[-1][1])))):
                raise ValueError(f"{method}/{query_id} không đủ điều kiện retry validation thủ công.")
        manual_validation_pairs = frozenset(requested)
    if args.manual_http_400_pair:
        method, separator, query_id = args.manual_http_400_pair.partition("/")
        if (state["pending_pairs"] or not separator or method not in METHODS
                or query_id not in {case["query_id"] for case in cases}):
            raise ValueError("Cặp HTTP 400 không hợp lệ hoặc run còn pending.")
        history = store.history(method, query_id)
        if (not history or (history[-1][1]["status"] != "completed" and
                (len(history) != 1 or not is_manual_http_400_retry(history[-1][1])))):
            raise ValueError("Cặp HTTP 400 chỉ được chẩn đoán thủ công một lần.")
        manual_http_400_pairs = frozenset({(method, query_id)})
    if args.transport_recovery_pairs:
        transport_recovery_policy = load_transport_recovery_policy(directory, manifest)
        requested = [tuple(value.split("/", 1)) for value in args.transport_recovery_pairs]
        if (len(requested) != len(set(requested))
                or any(pair not in TRANSPORT_RECOVERY_PAIRS for pair in requested)):
            raise ValueError("Chỉ được chọn cặp đã khóa trong transport recovery policy.")
        for method, query_id in requested:
            history = store.history(method, query_id)
            if (not history or (history[-1][1]["status"] != "completed" and
                    (len(history) < manifest["execution"]["max_attempts_per_pair"]
                     or len(history) >= transport_recovery_policy["max_attempts_per_pair"]
                     or not is_retryable(history[-1][1])))):
                raise ValueError(f"{method}/{query_id} không đủ điều kiện transport recovery.")
        transport_recovery_pairs = frozenset(requested)
    if args.command in ("preflight", "run-batch", "resume"):
        shape = _preflight_local(args, kb)
        key_name = "GROQ_API_KEY"
        permission_name = "SUPPORTRAG_ALLOW_KB_TO_GROQ"
        key_present = bool(os.environ.get(key_name, "").strip())
        allowed = os.environ.get(permission_name) == "1"
        print(f"preflight run={args.run_id} cases={len(cases)} pairs=300 "
              f"attempts={state['attempts']}/{effective_cap} "
              f"saved_pairs={state['saved_pairs']} completed={state['completed']} "
              f"pending={state['pending_pairs']} retryable={state['retryable_pairs']} "
              f"cache={shape[0]}x{shape[1]} fixture={digest} "
              f"model={model_name} policy={args.policy_id or (groq_budget_policy['policy_id'] if groq_budget_policy else 'manifest_v1')} "
              f"timeout_s={effective_timeout} rpm={args.requests_per_minute} "
              f"rpd={args.requests_per_day} "
              f"tpm={args.tokens_per_minute} "
              f"tpd={effective_tokens_per_day} "
              f"execution_token_cap={groq_budget_policy['max_tokens_per_execution'] if groq_budget_policy else 'n/a'} "
              f"key_present={key_present} kb_permission={allowed}")
        if args.command == "preflight":
            return 0
        if not key_present or not allowed:
            raise ValueError(f"Live cần {key_name} và {permission_name}=1.")
        with exclusive_run_lock(directory):
            store = FullMeetingRunStore(directory, manifest, create=True)
            store.inspect(cases)
            llm = GroqClient(os.environ[key_name], model_name=model_name,
                             timeout_seconds=effective_timeout)
            try:
                retrieval = load_knowledge_base_service(
                    "meeting_full", method="reranker", kb_root=args.kb_root,
                    cache_root=args.cache_root, model_dir=args.model_dir,
                    reranker_dir=args.reranker_dir, batch_size=args.batch_size,
                    torch_threads=args.torch_threads,
                )
                search, prompt = SearchCapture(retrieval), PromptCapture(llm)
                service = KnowledgeBaseAnswerService(search, prompt, allow_external_context=True)
                runner = run_full_remaining if args.command == "resume" else run_full_batch
                batch = () if args.command == "resume" else (args.batch_id,)
                run_options = {
                    "max_requests": args.max_requests,
                    "max_total_attempts": effective_cap,
                    "requests_per_minute": args.requests_per_minute,
                    "requests_per_day": args.requests_per_day,
                    "retry_errors": args.retry_errors,
                    "manual_validation_pairs": manual_validation_pairs,
                    "manual_http_400_pairs": manual_http_400_pairs,
                    "transport_recovery_policy": transport_recovery_policy,
                    "transport_recovery_pairs": transport_recovery_pairs,
                    "policy": policy,
                    **({"groq_budget_policy": groq_budget_policy,
                        "execution_budget": ExecutionTokenBudget(
                            groq_budget_policy["max_tokens_per_execution"], uuid4().hex)}
                       if groq_budget_policy is not None else {}),
                    "tokens_per_minute": args.tokens_per_minute,
                    "tokens_per_day": effective_tokens_per_day,
                    "estimated_tokens_per_request": args.estimated_tokens_per_request,
                }
                if args.command == "resume":
                    def report_batch(batch_id, batch_summary):
                        progress = batch_summary["run_progress"]
                        if progress["new_requests"] or progress["stop_reason"]:
                            print(f"batch={batch_id} new={progress['new_requests']} "
                                  f"saved={progress['saved_pairs']}/300 "
                                  f"completed={progress['completed']} "
                                  f"pending={progress['pending_pairs']} "
                                  f"attempts={progress['attempts']} "
                                  f"hybrid={batch_summary['hybrid']['completed']} "
                                  f"reranker={batch_summary['reranker']['completed']} "
                                  f"categories=" + ",".join(
                                      f"{name}:H{values['hybrid']['completed']}/R{values['reranker']['completed']}"
                                      for name, values in batch_summary['by_category'].items()) + " "
                                  f"stop={progress['stop_reason']}", flush=True)
                    run_options["on_batch"] = report_batch
                summary = runner(
                    cases, *batch, store, service, search, prompt,
                    **run_options,
                )
            finally:
                llm.close()
            # Lượt live chỉ cập nhật summary dẫn xuất; nhãn thủ công vẫn nằm trong judgments/.
            summary["manual"] = summarize_manual_full(cases, store)
            write_json_atomic(directory / "summary.json", summary)
        print(f"saved_pairs={summary['run_progress']['saved_pairs']}/300 "
              f"new_requests={summary['run_progress']['new_requests']} "
              f"total_attempts={summary['run_progress']['attempts']} "
              f"stop={summary['run_progress']['stop_reason']} "
              f"execution_tokens={summary['run_progress'].get('execution_tokens_used', 'n/a')} "
              f"output={directory}")
        return 0
    if not (directory / "manifest.json").is_file():
        raise FileNotFoundError("Run chưa được tạo; cần run-batch trước khi xuất/chấm.")
    if args.command == "export-review":
        index, scores = export_review_batch(
            cases, args.batch_id, store, cohort_query_ids=cohort_query_ids,
            cohort_id=args.cohort_id)
        print(f"review_index={index}\nscores_json={scores}")
    elif args.command == "import-scores":
        source = args.scores_file.expanduser().resolve()
        if not source.is_relative_to(directory / "review_exports"):
            raise ValueError("scores-file phải thuộc review_exports của run này.")
        cohort_root = directory / "review_exports" / f"cohort_{COHORT_ID}"
        if args.cohort_id is not None and not source.is_relative_to(cohort_root):
            raise ValueError("scores-file phải thuộc review_exports của cohort đã chọn.")
        if args.cohort_id is None and source.is_relative_to(cohort_root):
            raise ValueError("scores-file thuộc cohort; cần --cohort-id.")
        count = import_review_batch(source, cases, store,
                                    cohort_query_ids=cohort_query_ids)
        print(f"imported_approved={count}")
    else:
        summary = summarize_full_run(cases, store)
        summary["manual"] = summarize_manual_full(cases, store)
        write_json_atomic(directory / "summary.json", summary)
        print(json.dumps({"run_progress": summary["run_progress"],
                          "by_method": {method: {"completed": summary[method]["completed"],
                                                 "status_counts": summary[method]["status_counts"]}
                                        for method in METHODS},
                          "by_category": {
                              category: {method: {"completed": value[method]["completed"],
                                                 "status_counts": value[method]["status_counts"]}
                                         for method in METHODS}
                              for category, value in summary["by_category"].items()},
                          "by_policy": {name: {"attempts": value["attempts"],
                                               "latest_pairs": value["latest_pairs"],
                                               "attempt_status_counts": value["attempt_status_counts"],
                                               "failed_total_latency_ms": value["failed_total_latency_ms"]}
                                        for name, value in summary["by_policy"].items()},
                          "error_breakdown": summary["error_breakdown"],
                          "manual_overall": {method: summary["manual"][method]["overall"]
                                             for method in METHODS}},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
