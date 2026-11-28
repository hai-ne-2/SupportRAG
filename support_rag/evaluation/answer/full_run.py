"""Run 300 cặp Meeting Full: attempt bất biến và batch cố định."""

from __future__ import annotations

import json
import os
import re
import time
import fcntl
from dataclasses import dataclass
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from support_rag.core.io import write_json_atomic
from support_rag.evaluation.answer.metrics import _percentile
from support_rag.evaluation.answer.meeting_metrics import summarize_meeting_answers
from support_rag.evaluation.answer.recovery_policy import (
    POLICY_ID, GROQ_BUDGET_POLICY_ID, groq_budget_path, groq_budget_sha256,
    load_groq_budget_policy, load_recovery_policy, policy_sha256,
    TRANSPORT_RECOVERY_ID, TRANSPORT_RECOVERY_PAIRS,
    load_transport_recovery_policy, transport_recovery_path, transport_recovery_sha256,
)
from support_rag.evaluation.answer.meeting_runner import (
    METHODS, MeetingAnswerRunStore, PromptCapture, SearchCapture, _write_once,
    run_meeting_answer_case,
)
from support_rag.services.answer import KnowledgeBaseAnswerService


BATCH_SIZE = 10
MAX_ATTEMPTS_PER_PAIR = 3
TRANSIENT_HTTP = {408, 429, 500, 502, 503, 504}
ID_PATTERN = re.compile(r"^[a-z0-9_-]+$")


@dataclass
class ExecutionTokenBudget:
    """Ngân sách của đúng một lần gọi CLI; lịch sử provider vẫn tính riêng."""

    limit: int
    session_id: str
    spent: int = 0

    def __post_init__(self) -> None:
        if self.limit <= 0 or self.spent < 0 or not ID_PATTERN.fullmatch(self.session_id):
            raise ValueError("Ngân sách hoặc session ID không hợp lệ.")

    def can_reserve(self, tokens: int) -> bool:
        return self.spent + tokens <= self.limit

    def account(self, row: Mapping[str, Any], estimate: int) -> None:
        self.spent += _accounted_tokens(row, estimate)


@contextmanager
def exclusive_run_lock(directory: Path):
    """Ngăn hai CLI cùng run vượt cap hoặc gọi trùng cặp trong một tiến trình khác."""
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / "run.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Run khác đang xử lý; không khởi chạy song song.") from exc
        yield
    finally:
        os.close(fd)


def select_full_batch(cases: Sequence[Mapping[str, Any]], batch_id: int) -> list[Mapping[str, Any]]:
    """Thứ tự fixture cố định quyết định 15 batch; không chọn theo output retrieval."""
    if len(cases) != 150 or type(batch_id) is not int or not 1 <= batch_id <= 15:
        raise ValueError("Meeting Full cần đúng 150 cases và batch ID 1..15.")
    return list(cases[(batch_id - 1) * BATCH_SIZE:batch_id * BATCH_SIZE])


class FullMeetingRunStore:
    """Một manifest cố định; mỗi request có marker và result riêng, không ghi đè."""

    def __init__(self, directory: Path, manifest: Mapping[str, Any], *, create: bool = False) -> None:
        self.directory = Path(directory)
        self.manifest = dict(manifest)
        MeetingAnswerRunStore(directory, manifest, create=create)

    def _paths(self, method: str, query_id: str, number: int) -> tuple[Path, Path]:
        if method not in METHODS or not ID_PATTERN.fullmatch(query_id) or number < 1:
            raise ValueError("Method/query/attempt không hợp lệ.")
        name = f"{number:02d}.json"
        return (self.directory / "attempts" / method / query_id / name,
                self.directory / "attempt_results" / method / query_id / name)

    def attempt_cap(self, method: str, query_id: str) -> int:
        """Chỉ bốn cặp đã khóa trong policy được thêm tối đa hai lượt."""
        if ((method, query_id) in TRANSPORT_RECOVERY_PAIRS
                and transport_recovery_path(self.directory).is_file()):
            return load_transport_recovery_policy(self.directory, self.manifest)["max_attempts_per_pair"]
        return MAX_ATTEMPTS_PER_PAIR

    def history(self, method: str, query_id: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        marker_dir, result_dir = (path.parent for path in self._paths(method, query_id, 1))
        markers = sorted(marker_dir.glob("*.json"))
        results = sorted(result_dir.glob("*.json"))
        expected = [f"{number:02d}.json" for number in range(1, len(markers) + 1)]
        if (len(markers) > self.attempt_cap(method, query_id) or
                [path.name for path in markers] != expected or
                [path.name for path in results] != expected[:len(results)] or
                len(results) != len(markers)):
            raise RuntimeError(f"Attempt chưa rõ kết quả hoặc thứ tự bị lỗi: {method}/{query_id}.")
        history = []
        for number, (marker_path, result_path) in enumerate(zip(markers, results), 1):
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
            row = json.loads(result_path.read_text(encoding="utf-8"))
            if (marker.get("query_id") != query_id or marker.get("method") != method
                    or marker.get("attempt") != number
                    or marker.get("run_id") != self.manifest["run_id"]
                    or row.get("query_id") != query_id
                    or row.get("retrieval_method") != method
                    or row.get("execution", {}).get("attempt") != number
                    or row.get("execution", {}).get("run_id") != self.manifest["run_id"]
                    or row.get("model_name") != self.manifest.get("model_name", row.get("model_name"))):
                raise ValueError("Attempt/result không khớp cặp query-method.")
            execution = row["execution"]
            if "policy_id" in marker:
                policy = load_recovery_policy(self.directory, self.manifest, marker["policy_id"])
                if (marker.get("policy_sha256") != policy_sha256(self.directory, marker["policy_id"])
                        or marker.get("effective_generation") != policy["generation"]
                        or marker.get("effective_execution") != policy["execution"]
                        or execution.get("policy_id") != marker["policy_id"]
                        or execution.get("policy_sha256") != marker["policy_sha256"]
                        or execution.get("effective_timeout_seconds") != policy["generation"]["timeout_seconds"]):
                    raise ValueError("Attempt recovery không khớp policy bất biến.")
            elif any(key in execution for key in ("policy_id", "policy_sha256",
                                                "effective_timeout_seconds")):
                raise ValueError("Result cũ có metadata policy nhưng marker không có.")
            if "groq_budget_policy_id" in marker:
                groq_policy = load_groq_budget_policy(self.directory, self.manifest)
                if (marker["groq_budget_policy_id"] != GROQ_BUDGET_POLICY_ID
                        or marker.get("groq_budget_policy_sha256") != groq_budget_sha256(self.directory)
                        or marker.get("effective_provider_limits") != groq_policy["provider_limits"]
                        or marker.get("max_tokens_per_execution") != groq_policy["max_tokens_per_execution"]
                        or not ID_PATTERN.fullmatch(marker.get("execution_session_id", ""))
                        or any(execution.get(key) != marker[key] for key in (
                            "groq_budget_policy_id", "groq_budget_policy_sha256",
                            "execution_session_id", "max_tokens_per_execution"))):
                    raise ValueError("Attempt không khớp Groq budget policy bất biến.")
            elif any(key in execution for key in ("groq_budget_policy_id", "groq_budget_policy_sha256",
                                                "execution_session_id", "max_tokens_per_execution")):
                raise ValueError("Result có metadata phiên nhưng marker không có.")
            if number > MAX_ATTEMPTS_PER_PAIR:
                recovery = load_transport_recovery_policy(self.directory, self.manifest)
                if (f"{method}/{query_id}" not in recovery["pairs"]
                        or marker.get("transport_recovery_id") != TRANSPORT_RECOVERY_ID
                        or marker.get("transport_recovery_sha256") != transport_recovery_sha256(self.directory)
                        or execution.get("transport_recovery_id") != marker["transport_recovery_id"]
                        or execution.get("transport_recovery_sha256") != marker["transport_recovery_sha256"]):
                    raise ValueError("Attempt mở rộng không khớp transport recovery policy.")
            elif any(key in marker or key in execution for key in
                     ("transport_recovery_id", "transport_recovery_sha256")):
                raise ValueError("Attempt thường không được gắn transport recovery policy.")
            if marker.get("retry_reason") != execution.get("retry_reason"):
                raise ValueError("Result không khớp lý do retry thủ công.")
            if "retry_reason" in marker and marker["retry_reason"] not in {
                    "manual_validation_retry", "manual_http_400_diagnostic",
                    "transport_recovery_retry"}:
                raise ValueError("Lý do retry thủ công không hợp lệ.")
            if "retry_reason" in marker and (number < 2 or not (
                    is_manual_validation_retry(history[-1][1])
                    if marker["retry_reason"] == "manual_validation_retry"
                    else is_manual_http_400_retry(history[-1][1])
                    if marker["retry_reason"] == "manual_http_400_diagnostic"
                    else number > MAX_ATTEMPTS_PER_PAIR and is_retryable(history[-1][1]))):
                raise ValueError("Lý do retry thủ công không khớp attempt trước.")
            if number > MAX_ATTEMPTS_PER_PAIR and marker.get("retry_reason") != "transport_recovery_retry":
                raise ValueError("Attempt mở rộng thiếu lý do transport recovery.")
            history.append((marker, row))
        return history

    def inspect(self, cases: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        count = completed = retryable = 0
        rows: list[dict[str, Any]] = []
        starts = []
        expected_markers: set[Path] = set()
        expected_results: set[Path] = set()
        for case in cases:
            for method in METHODS:
                history = self.history(method, case["query_id"])
                count += len(history)
                starts.extend(float(marker["started_epoch"]) for marker, _ in history)
                for number in range(1, len(history) + 1):
                    marker_path, result_path = self._paths(method, case["query_id"], number)
                    expected_markers.add(marker_path)
                    expected_results.add(result_path)
                if history:
                    row = history[-1][1]
                    rows.append(row)
                    completed += row["status"] == "completed"
                    retryable += is_retryable(row) and len(history) < self.attempt_cap(method, case["query_id"])
        if (set((self.directory / "attempts").rglob("*.json")) != expected_markers or
                set((self.directory / "attempt_results").rglob("*.json")) != expected_results):
            raise ValueError("Có attempt/result ngoài danh sách 300 cặp cố định.")
        if (self.directory / "recovery_policies" / f"{POLICY_ID}.json").is_file():
            activation = load_recovery_policy(self.directory, self.manifest)["activation"]
            approved = len(list((self.directory / "judgments").rglob("*.json")))
            if (count < activation["attempts"] or completed < activation["completed"]
                    or approved < activation["approved_judgments"]):
                raise ValueError("Dữ liệu tại mốc kích hoạt recovery policy đã bị thiếu.")
        if groq_budget_path(self.directory).is_file():
            activation = load_groq_budget_policy(self.directory, self.manifest)["activation"]
            if count < activation["attempts"] or completed < activation["completed"]:
                raise ValueError("Dữ liệu tại mốc kích hoạt Groq budget policy đã bị thiếu.")
        if transport_recovery_path(self.directory).is_file():
            activation = load_transport_recovery_policy(self.directory, self.manifest)["activation"]
            if count < activation["attempts"] or completed < activation["completed"]:
                raise ValueError("Dữ liệu tại mốc kích hoạt transport recovery đã bị thiếu.")
        return {"attempts": count, "saved_pairs": len(rows), "completed": completed,
                "pending_pairs": len(cases) * len(METHODS) - len(rows),
                "retryable_pairs": retryable, "rows": rows, "attempt_epochs": starts}

    def reserve(self, method: str, query_id: str, batch_id: int, now: float,
                policy: Mapping[str, Any] | None = None,
                groq_budget_policy: Mapping[str, Any] | None = None,
                execution_budget: ExecutionTokenBudget | None = None,
                transport_recovery_policy: Mapping[str, Any] | None = None,
                retry_reason: str | None = None) -> int:
        if policy is None and (self.directory / "recovery_policies" / f"{POLICY_ID}.json").exists():
            raise ValueError("Run đã kích hoạt recovery policy; attempt mới phải dùng policy.")
        if groq_budget_policy is None and groq_budget_path(self.directory).is_file():
            raise ValueError("Run đã kích hoạt Groq budget policy; attempt mới phải dùng policy.")
        number = len(self.history(method, query_id)) + 1
        if number > self.attempt_cap(method, query_id):
            raise ValueError("Đã hết số attempts cho cặp query-method.")
        if (number > MAX_ATTEMPTS_PER_PAIR) != (transport_recovery_policy is not None):
            raise ValueError("Attempt mở rộng cần transport recovery policy riêng.")
        if (retry_reason == "transport_recovery_retry") != (number > MAX_ATTEMPTS_PER_PAIR):
            raise ValueError("Lý do transport recovery chỉ dành cho attempt mở rộng.")
        marker_path, _ = self._paths(method, query_id, number)
        marker = {"method": method, "query_id": query_id, "attempt": number,
                  "batch_id": batch_id, "run_id": self.manifest["run_id"],
                  "started_epoch": now,
                  "started_utc": datetime.fromtimestamp(now, timezone.utc).isoformat()}
        if retry_reason is not None:
            if retry_reason not in {"manual_validation_retry", "manual_http_400_diagnostic",
                                    "transport_recovery_retry"} or number < 2:
                raise ValueError("Lý do retry thủ công không hợp lệ.")
            marker["retry_reason"] = retry_reason
        if transport_recovery_policy is not None:
            verified = load_transport_recovery_policy(self.directory, self.manifest)
            if (dict(transport_recovery_policy) != verified
                    or f"{method}/{query_id}" not in verified["pairs"]
                    or retry_reason != "transport_recovery_retry"
                    or not is_retryable(self.history(method, query_id)[-1][1])):
                raise ValueError("Transport recovery không khớp cặp hoặc lỗi tạm thời.")
            marker.update({"transport_recovery_id": TRANSPORT_RECOVERY_ID,
                           "transport_recovery_sha256": transport_recovery_sha256(self.directory)})
        if policy is not None:
            verified = load_recovery_policy(self.directory, self.manifest, policy["policy_id"])
            if dict(policy) != verified:
                raise ValueError("Policy truyền vào khác policy đã lưu.")
            marker.update({"policy_id": policy["policy_id"],
                           "policy_sha256": policy_sha256(self.directory, policy["policy_id"]),
                           "effective_generation": policy["generation"],
                           "effective_execution": policy["execution"]})
        if groq_budget_policy is not None:
            verified = load_groq_budget_policy(self.directory, self.manifest)
            if (dict(groq_budget_policy) != verified or execution_budget is None
                    or execution_budget.limit != verified["max_tokens_per_execution"]):
                raise ValueError("Groq budget policy hoặc ngân sách phiên không hợp lệ.")
            marker.update({"groq_budget_policy_id": GROQ_BUDGET_POLICY_ID,
                           "groq_budget_policy_sha256": groq_budget_sha256(self.directory),
                           "effective_provider_limits": verified["provider_limits"],
                           "max_tokens_per_execution": execution_budget.limit,
                           "execution_session_id": execution_budget.session_id})
        _write_once(marker_path, marker)
        return number

    def save(self, row: dict[str, Any], method: str, query_id: str, number: int, batch_id: int) -> None:
        marker_path, result_path = self._paths(method, query_id, number)
        if not marker_path.is_file():
            raise RuntimeError("Chưa ghi attempt marker.")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        row["execution"] = {"run_id": self.manifest["run_id"], "batch_id": batch_id,
                            "attempt": number, "started_utc": marker["started_utc"]}
        if "policy_id" in marker:
            row["execution"].update({"policy_id": marker["policy_id"],
                                     "policy_sha256": marker["policy_sha256"],
                                     "effective_timeout_seconds": marker["effective_generation"]["timeout_seconds"]})
        if "groq_budget_policy_id" in marker:
            row["execution"].update({key: marker[key] for key in (
                "groq_budget_policy_id", "groq_budget_policy_sha256",
                "max_tokens_per_execution", "execution_session_id")})
        if "retry_reason" in marker:
            row["execution"]["retry_reason"] = marker["retry_reason"]
        if "transport_recovery_id" in marker:
            row["execution"].update({key: marker[key] for key in
                                     ("transport_recovery_id", "transport_recovery_sha256")})
        _write_once(result_path, row)


def is_retryable(row: Mapping[str, Any]) -> bool:
    """Chỉ retry lỗi tạm thời; 404 và lỗi citation không thuộc diện này."""
    if row.get("status") != "generation_error":
        return False
    error = row.get("error") or {}
    code = error.get("http_status")
    if code is not None:
        return code in TRANSIENT_HTTP
    return error.get("type") in {"LLMUnavailable", "LLMTimeout", "LLMRateLimited"}


def is_manual_validation_retry(row: Mapping[str, Any]) -> bool:
    """Chỉ cho người vận hành gọi lại output sai validation; không tự sửa output."""
    return (row.get("status") in {"generation_error", "citation_error"}
            and (row.get("error") or {}).get("type") == "InvalidLLMResponse")


def is_manual_http_400_retry(row: Mapping[str, Any]) -> bool:
    """HTTP 400 không được retry tự động; chỉ một lượt chẩn đoán có chọn cặp."""
    error = row.get("error") or {}
    return (row.get("status") == "generation_error"
            and error.get("type") == "LLMUnavailable"
            and error.get("http_status") == 400)


def retry_delay_seconds(row: Mapping[str, Any], attempts: int) -> int:
    """429 đợi quota lâu hơn; các lần chờ 503/timeout tăng theo cấp số nhân."""
    error = row.get("error") or {}
    base = 60 if error.get("http_status") == 429 or error.get("type") == "LLMRateLimited" else 5
    delay = base * (2 ** (attempts - 1))
    retry_after = error.get("retry_after_seconds")
    if isinstance(retry_after, (int, float)) and retry_after >= 0:
        elapsed = (row.get("timings_ms") or {}).get("total")
        response_seconds = elapsed / 1000 if isinstance(elapsed, (int, float)) else 0
        return max(delay, int(response_seconds + retry_after + 0.999))
    return delay


def _quota_history(
    cases: Sequence[Mapping[str, Any]], store: FullMeetingRunStore, estimate: int,
) -> tuple[list[tuple[float, int]], float]:
    """Dùng toàn bộ attempts đã lưu, kể cả lỗi, để resume không quên quota."""
    events: list[tuple[float, int]] = []
    cooldown_until = 0.0
    for case in cases:
        for method in METHODS:
            for marker, row in store.history(method, case["query_id"]):
                started = float(marker["started_epoch"])
                events.append((started, _accounted_tokens(row, estimate)))
                if (row.get("error") or {}).get("http_status") == 429:
                    cooldown_until = max(cooldown_until, started + retry_delay_seconds(row, 1))
    return events, cooldown_until


def _accounted_tokens(row: Mapping[str, Any], estimate: int) -> int:
    """Dùng usage đã quyết toán; chỉ giữ reservation khi provider không báo usage."""
    usage = row.get("usage") or {}
    prompt, completion = usage.get("input_tokens"), usage.get("output_tokens")
    if (type(prompt) is int and type(completion) is int
            and prompt >= 0 and completion >= 0 and prompt + completion > 0):
        return prompt + completion
    return estimate


def wait_for_rate_slot(starts: list[float], rpm: int, *,
                       clock: Callable[[], float] = time.time,
                       sleeper: Callable[[float], None] = time.sleep) -> float:
    """Dùng thời điểm marker của các batch trước để giữ giới hạn request/phút."""
    if rpm <= 0:
        raise ValueError("requests_per_minute phải dương.")
    now = clock()
    recent = sorted(start for start in starts if now - 60 < start <= now)
    if len(recent) >= rpm:
        delay = max(0.0, recent[-rpm] + 60 - now)
        sleeper(delay)
        now = clock()
    return now


def run_full_batch(
    cases: Sequence[Mapping[str, Any]], batch_id: int, store: FullMeetingRunStore,
    service: KnowledgeBaseAnswerService, search: SearchCapture, prompt: PromptCapture,
    *, max_requests: int, max_total_attempts: int, requests_per_minute: int,
    requests_per_day: int,
    retry_errors: bool = False, clock: Callable[[], float] = time.time,
    sleeper: Callable[[float], None] = time.sleep,
    initial_consecutive_service_errors: int = 0,
    policy: Mapping[str, Any] | None = None,
    tokens_per_minute: int | None = None, tokens_per_day: int | None = None,
    estimated_tokens_per_request: int = 4000,
    groq_budget_policy: Mapping[str, Any] | None = None,
    execution_budget: ExecutionTokenBudget | None = None,
    manual_validation_pairs: frozenset[tuple[str, str]] = frozenset(),
    manual_http_400_pairs: frozenset[tuple[str, str]] = frozenset(),
    transport_recovery_policy: Mapping[str, Any] | None = None,
    transport_recovery_pairs: frozenset[tuple[str, str]] = frozenset(),
) -> dict[str, Any]:
    """Một lượt qua 20 cặp; retry chỉ khi được bật ở lần gọi sau."""
    if (not 1 <= max_requests <= 20 or not 300 <= max_total_attempts <= 900
            or requests_per_day <= 0):
        raise ValueError("Batch cap phải 1..20 và global cap phải 300..900.")
    if policy is not None and (max_total_attempts != policy["execution"]["max_total_attempts"]
                               or requests_per_minute != policy["execution"]["requests_per_minute"]
                               or requests_per_day != policy["execution"]["requests_per_day"]):
        raise ValueError("Giới hạn chạy khác recovery policy.")
    if (groq_budget_policy is None) != (execution_budget is None):
        raise ValueError("Groq budget policy và ngân sách phiên phải đi cùng nhau.")
    if groq_budget_policy is not None:
        verified = load_groq_budget_policy(store.directory, store.manifest)
        if (dict(groq_budget_policy) != verified or execution_budget is None
                or execution_budget.limit != verified["max_tokens_per_execution"]
                or tokens_per_day != verified["provider_limits"]["tokens_per_day"]
                or tokens_per_minute != verified["provider_limits"]["tokens_per_minute"]
                or requests_per_minute != verified["provider_limits"]["requests_per_minute"]
                or requests_per_day != verified["provider_limits"]["requests_per_day"]):
            raise ValueError("Giới hạn chạy khác Groq budget policy.")
    if transport_recovery_pairs:
        verified_transport = load_transport_recovery_policy(store.directory, store.manifest)
        if (transport_recovery_policy != verified_transport
                or not all(f"{method}/{query_id}" in verified_transport["pairs"]
                           for method, query_id in transport_recovery_pairs)
                or retry_errors or manual_validation_pairs or manual_http_400_pairs):
            raise ValueError("Transport recovery chỉ dành cho cặp đã duyệt và chạy riêng.")
    if ((tokens_per_minute is None) != (tokens_per_day is None)
            or estimated_tokens_per_request <= 0
            or (tokens_per_minute is not None and
                (tokens_per_minute < estimated_tokens_per_request
                 or tokens_per_day < estimated_tokens_per_request))):
        raise ValueError("TPM/TPD và token reservation không hợp lệ.")
    selected = select_full_batch(cases, batch_id)
    state = store.inspect(cases)
    if state["attempts"] > max_total_attempts:
        raise ValueError("Số attempts vượt global cap.")
    starts = state["attempt_epochs"]
    token_events, cooldown_until = _quota_history(cases, store, estimated_tokens_per_request)
    new_requests = 0
    consecutive_unavailable = initial_consecutive_service_errors
    stop_reason = None
    for case in selected:
        for method in METHODS:
            if new_requests >= max_requests or len(starts) >= max_total_attempts:
                break
            if ((manual_validation_pairs or manual_http_400_pairs or transport_recovery_pairs)
                    and (method, case["query_id"]) not in
                    manual_validation_pairs | manual_http_400_pairs | transport_recovery_pairs):
                continue
            if clock() < cooldown_until:
                stop_reason = "http_429_retry_after"
                break
            history = store.history(method, case["query_id"])
            manual_retry = (method, case["query_id"]) in manual_validation_pairs
            http_400_retry = (method, case["query_id"]) in manual_http_400_pairs
            transport_retry = (method, case["query_id"]) in transport_recovery_pairs
            if history:
                marker, previous = history[-1]
                if (not ((retry_errors and is_retryable(previous))
                         or (manual_retry and is_manual_validation_retry(previous))
                         or (http_400_retry and len(history) == 1
                             and is_manual_http_400_retry(previous))
                         or (transport_retry and len(history) >= MAX_ATTEMPTS_PER_PAIR
                             and is_retryable(previous)))
                        or len(history) >= (store.attempt_cap(method, case["query_id"])
                                           if transport_retry else MAX_ATTEMPTS_PER_PAIR)
                        or clock() < float(marker["started_epoch"]) +
                        retry_delay_seconds(previous, len(history))):
                    continue
            now = clock()
            if sum(now - 86400 < started <= now for started in starts) >= requests_per_day:
                stop_reason = "daily_request_cap"
                break
            if tokens_per_minute is not None:
                # Sau pilot, dùng mức cao nhất đã quan sát thay cho ước lượng thấp hơn.
                reservation = max(estimated_tokens_per_request,
                                  max((tokens for _, tokens in token_events), default=0))
                if reservation > tokens_per_minute or reservation > tokens_per_day:
                    stop_reason = "token_reservation_exceeds_cap"
                    break
                if execution_budget is not None and not execution_budget.can_reserve(reservation):
                    stop_reason = "execution_token_cap"
                    break
                if sum(tokens for epoch, tokens in token_events if now - 86400 < epoch <= now) + reservation > tokens_per_day:
                    stop_reason = "daily_token_cap"
                    break
                recent = sorted(epoch for epoch, tokens in token_events if now - 60 < epoch <= now)
                while (sum(tokens for epoch, tokens in token_events if now - 60 < epoch <= now)
                       + reservation > tokens_per_minute):
                    sleeper(max(0.0, recent[0] + 60 - now))
                    now = clock()
                    recent = sorted(epoch for epoch, tokens in token_events if now - 60 < epoch <= now)
            started = wait_for_rate_slot(starts, requests_per_minute, clock=clock, sleeper=sleeper)
            number = store.reserve(method, case["query_id"], batch_id, started, policy=policy,
                                   groq_budget_policy=groq_budget_policy,
                                   execution_budget=execution_budget,
                                   transport_recovery_policy=(transport_recovery_policy
                                                              if transport_retry else None),
                                   retry_reason=("manual_validation_retry" if manual_retry else
                                                 "manual_http_400_diagnostic" if http_400_retry else
                                                 "transport_recovery_retry" if transport_retry else None))
            starts.append(started)
            row = run_meeting_answer_case(case, method, service, search, prompt)
            store.save(row, method, case["query_id"], number, batch_id)
            if tokens_per_minute is not None:
                token_events.append((started, _accounted_tokens(row, estimated_tokens_per_request)))
            if execution_budget is not None:
                execution_budget.account(row, estimated_tokens_per_request)
            new_requests += 1
            error = row.get("error") or {}
            code = error.get("http_status")
            # Timeout/504 cũng là lỗi dịch vụ tạm thời; dừng sớm để tránh tiêu hết quota.
            unavailable = code in (408, 500, 502, 503, 504) or (
                code is None and error.get("type") in {"LLMUnavailable", "LLMTimeout"})
            consecutive_unavailable = consecutive_unavailable + 1 if unavailable else 0
            if code == 429:
                stop_reason = "http_429_quota"
            elif consecutive_unavailable >= 2:
                stop_reason = "service_unavailable_twice"
            if stop_reason:
                break
        if stop_reason:
            break
    summary = summarize_full_run(cases, store)
    summary["run_progress"]["new_requests"] = new_requests
    summary["run_progress"]["stop_reason"] = stop_reason
    summary["run_progress"]["consecutive_service_errors"] = consecutive_unavailable
    if execution_budget is not None:
        summary["run_progress"]["execution_tokens_used"] = execution_budget.spent
        summary["run_progress"]["max_tokens_per_execution"] = execution_budget.limit
    write_json_atomic(store.directory / "summary.json", summary)
    return summary


def run_full_remaining(
    cases: Sequence[Mapping[str, Any]], store: FullMeetingRunStore,
    service: KnowledgeBaseAnswerService, search: SearchCapture, prompt: PromptCapture,
    *, max_requests: int, max_total_attempts: int, requests_per_minute: int,
    requests_per_day: int, retry_errors: bool = False,
    on_batch: Callable[[int, Mapping[str, Any]], None] | None = None,
    policy: Mapping[str, Any] | None = None,
    tokens_per_minute: int | None = None, tokens_per_day: int | None = None,
    estimated_tokens_per_request: int = 4000,
    groq_budget_policy: Mapping[str, Any] | None = None,
    execution_budget: ExecutionTokenBudget | None = None,
    manual_validation_pairs: frozenset[tuple[str, str]] = frozenset(),
    manual_http_400_pairs: frozenset[tuple[str, str]] = frozenset(),
    transport_recovery_policy: Mapping[str, Any] | None = None,
    transport_recovery_pairs: frozenset[tuple[str, str]] = frozenset(),
) -> dict[str, Any]:
    """Đi qua các batch trong một lượt, ưu tiên cặp chưa thử trước các lần retry."""
    if not 1 <= max_requests <= 300:
        raise ValueError("Lượt resume cần giới hạn 1..300 requests.")
    if retry_errors and store.inspect(cases)["pending_pairs"]:
        raise ValueError("Cần hoàn tất cặp chưa thử trước khi bật --retry-errors.")
    total_new = 0
    streak = 0
    stop_reason = None
    for batch_id in range(1, 16):
        available = max_total_attempts - store.inspect(cases)["attempts"]
        if available <= 0:
            stop_reason = "global_attempt_cap"
            break
        remaining = max_requests - total_new
        if remaining <= 0:
            stop_reason = "session_request_cap"
            break
        summary = run_full_batch(
            cases, batch_id, store, service, search, prompt,
            max_requests=min(20, remaining, available),
            max_total_attempts=max_total_attempts,
            requests_per_minute=requests_per_minute,
            requests_per_day=requests_per_day,
            retry_errors=retry_errors,
            initial_consecutive_service_errors=streak,
            policy=policy,
            groq_budget_policy=groq_budget_policy,
            execution_budget=execution_budget,
            manual_validation_pairs=manual_validation_pairs,
            manual_http_400_pairs=manual_http_400_pairs,
            transport_recovery_policy=transport_recovery_policy,
            transport_recovery_pairs=transport_recovery_pairs,
            tokens_per_minute=tokens_per_minute, tokens_per_day=tokens_per_day,
            estimated_tokens_per_request=estimated_tokens_per_request,
        )
        progress = summary["run_progress"]
        total_new += progress["new_requests"]
        streak = progress["consecutive_service_errors"]
        if on_batch is not None:
            on_batch(batch_id, summary)
        if progress["stop_reason"]:
            stop_reason = progress["stop_reason"]
            break
    summary = summarize_full_run(cases, store)
    summary["run_progress"].update(new_requests=total_new, stop_reason=stop_reason,
                                   consecutive_service_errors=streak)
    if execution_budget is not None:
        summary["run_progress"]["execution_tokens_used"] = execution_budget.spent
        summary["run_progress"]["max_tokens_per_execution"] = execution_budget.limit
    write_json_atomic(store.directory / "summary.json", summary)
    return summary


def summarize_full_run(cases: Sequence[Mapping[str, Any]], store: FullMeetingRunStore) -> dict[str, Any]:
    state = store.inspect(cases)
    rows = state.pop("rows")
    state.pop("attempt_epochs")
    summary = summarize_meeting_answers(rows, planned_per_method=len(cases))
    summary["run_id"] = store.manifest["run_id"]
    summary["fixture_sha256"] = store.manifest["fixture_sha256"]
    for method in METHODS:
        summary[method]["execution_success_rate"] = summary[method]["completion_rate"]
    summary["by_category"] = {
        category: summarize_meeting_answers(
            [row for row in rows if row["category"] == category],
            planned_per_method=sum(case["category"] == category for case in cases),
        )
        for category in sorted({case["category"] for case in cases})
    }
    summary["run_progress"] = {"planned": len(cases) * len(METHODS), **state}
    error_breakdown: dict[str, dict[str, list[str]]] = {method: {} for method in METHODS}
    for row in rows:
        if row["status"] == "completed":
            continue
        error = row.get("error") or {}
        code = error.get("http_status", "none")
        label = f"{row['status']}:{error.get('type', 'unknown')}:http_{code}"
        error_breakdown[row["retrieval_method"]].setdefault(label, []).append(row["query_id"])
    summary["error_breakdown"] = {
        method: {label: {"count": len(ids), "query_ids": sorted(ids)}
                 for label, ids in groups.items()}
        for method, groups in error_breakdown.items()
    }
    by_policy: dict[str, dict[str, Any]] = {}
    for case in cases:
        for method in METHODS:
            history = store.history(method, case["query_id"])
            for marker, row in history:
                policy_id = marker.get("policy_id", marker.get("groq_budget_policy_id", "manifest_v1"))
                group = by_policy.setdefault(policy_id, {"attempt_rows": [], "latest_rows": []})
                group["attempt_rows"].append(row)
            if history:
                marker, row = history[-1]
                policy_id = marker.get("policy_id", marker.get("groq_budget_policy_id", "manifest_v1"))
                by_policy[policy_id]["latest_rows"].append(row)
    summary["by_policy"] = {}
    for policy_id, group in by_policy.items():
        attempts = group["attempt_rows"]
        latest = group["latest_rows"]
        failed = [float(row["timings_ms"]["total"]) for row in attempts
                  if row["status"] != "completed" and row["timings_ms"].get("total") is not None]
        planned = {method: sum(row["retrieval_method"] == method for row in latest)
                   for method in METHODS}
        summary["by_policy"][policy_id] = {
            "attempts": len(attempts),
            "attempt_status_counts": dict(Counter(row["status"] for row in attempts)),
            "latest_pairs": len(latest),
            "latest": summarize_meeting_answers(latest, planned_per_method=planned),
            "failed_total_latency_ms": {"count": len(failed),
                                         "p50_ms": _percentile(failed, 50),
                                         "p95_ms": _percentile(failed, 95)},
        }
    if len(by_policy) > 1:
        summary["latency_policy_note"] = (
            "Overall latency gộp nhiều timeout policies; dùng by_policy để so sánh latency.")
    return summary


