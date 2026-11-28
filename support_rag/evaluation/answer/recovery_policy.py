"""Chính sách phục hồi bất biến cho run Meeting Full đã có manifest cố định."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from support_rag.evaluation.answer.meeting_runner import _write_once


POLICY_ID = "recovery_v2"
POLICY_VERSION = 2
RECOVERY_TIMEOUT_SECONDS = 30
RECOVERY_MAX_TOTAL_ATTEMPTS = 750
GROQ_BUDGET_POLICY_ID = "groq_execution_v1"
GROQ_BUDGET_VERSION = 1
MAX_TOKENS_PER_EXECUTION = 180000
TRANSPORT_RECOVERY_ID = "groq_transport_recovery_v1"
TRANSPORT_RECOVERY_VERSION = 1
TRANSPORT_RECOVERY_PAIRS = frozenset({
    ("hybrid", "mf-112"),
    ("reranker", "mf-106"),
    ("reranker", "mf-138"),
    ("reranker", "mf-149"),
})
TRANSPORT_RECOVERY_MAX_ATTEMPTS = 5


def policy_path(directory: Path, policy_id: str) -> Path:
    if policy_id != POLICY_ID:
        raise ValueError("Recovery policy ID không được hỗ trợ.")
    return Path(directory) / "recovery_policies" / f"{policy_id}.json"


def policy_sha256(directory: Path, policy_id: str) -> str:
    return hashlib.sha256(policy_path(directory, policy_id).read_bytes()).hexdigest()


def _expected_settings(manifest: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    generation = manifest["generation"]
    execution = manifest["execution"]
    if (manifest.get("run_id") != "full_v1" or
            manifest.get("scope") != "full_150_by_2" or
            generation != {"timeout_seconds": 15, "max_attempts": 1,
                       "max_output_tokens": 512, "temperature": 0}
            or execution.get("max_total_attempts") != 360
            or execution.get("max_attempts_per_pair") != 3):
        raise ValueError("Recovery v2 chỉ áp dụng cho manifest full_v1 gốc.")
    return (
        {**generation, "model_name": manifest["model_name"],
         "timeout_seconds": RECOVERY_TIMEOUT_SECONDS},
        {"max_total_attempts": RECOVERY_MAX_TOTAL_ATTEMPTS,
         "max_attempts_per_pair": 3,
         "requests_per_minute": execution["requests_per_minute"],
         "requests_per_day": execution["requests_per_day"]},
    )


def load_recovery_policy(directory: Path, manifest: Mapping[str, Any],
                         policy_id: str = POLICY_ID) -> dict[str, Any]:
    """Kiểm tra policy và hash manifest trên đĩa trước khi dùng cho attempt mới."""
    path = policy_path(directory, policy_id)
    value = json.loads(path.read_text(encoding="utf-8"))
    manifest_path = Path(directory) / "manifest.json"
    saved_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    generation, execution = _expected_settings(saved_manifest)
    if saved_manifest != dict(manifest):
        raise ValueError("Manifest trên đĩa khác manifest đang sử dụng.")
    if (set(value) != {"policy_id", "version", "manifest_sha256", "generation",
                       "execution", "activation"}
            or value["policy_id"] != policy_id or value["version"] != POLICY_VERSION
            or value["manifest_sha256"] != hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            or value["generation"] != generation or value["execution"] != execution):
        raise ValueError("Recovery policy không khớp manifest hoặc cấu hình đã khóa.")
    activation = value["activation"]
    if (not isinstance(activation, dict)
            or set(activation) != {"attempts", "completed", "approved_judgments"}
            or any(type(number) is not int or number < 0 for number in activation.values())
            or activation["completed"] > activation["attempts"]
            or activation["approved_judgments"] > activation["attempts"]):
        raise ValueError("Mốc kích hoạt recovery policy không hợp lệ.")
    return value


def prepare_recovery_policy(directory: Path, manifest: Mapping[str, Any], *,
                            attempts: int, completed: int,
                            approved_judgments: int) -> dict[str, Any]:
    """Tạo một lần; cùng ID với nội dung khác phải dừng thay vì ghi đè."""
    path = policy_path(directory, POLICY_ID)
    if path.exists():
        return load_recovery_policy(directory, manifest)
    manifest_path = Path(directory) / "manifest.json"
    if json.loads(manifest_path.read_text(encoding="utf-8")) != dict(manifest):
        raise ValueError("Manifest trên đĩa khác manifest đang sử dụng.")
    generation, execution = _expected_settings(manifest)
    if (any(type(number) is not int or number < 0
            for number in (attempts, completed, approved_judgments))
            or not completed <= attempts < RECOVERY_MAX_TOTAL_ATTEMPTS
            or approved_judgments > attempts):
        raise ValueError("Mốc kích hoạt recovery policy không hợp lệ.")
    value = {"policy_id": POLICY_ID, "version": POLICY_VERSION,
             "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
             "generation": generation, "execution": execution,
             "activation": {"attempts": attempts, "completed": completed,
                            "approved_judgments": approved_judgments}}
    _write_once(path, value)
    return load_recovery_policy(directory, manifest)


def groq_budget_path(directory: Path) -> Path:
    return Path(directory) / "recovery_policies" / f"{GROQ_BUDGET_POLICY_ID}.json"


def groq_budget_sha256(directory: Path) -> str:
    return hashlib.sha256(groq_budget_path(directory).read_bytes()).hexdigest()


def load_groq_budget_policy(directory: Path, manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Policy mới chỉ đổi TPD đã xác nhận; không sửa giới hạn khác hay manifest."""
    root = Path(directory)
    saved = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    value = json.loads(groq_budget_path(root).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Groq budget policy không hợp lệ.")
    original = saved.get("execution", {})
    limits = value.get("provider_limits", {})
    activation = value.get("activation", {})
    if (saved != dict(manifest) or saved.get("run_id") != "full_v3_groq20b"
            or saved.get("provider") != "groq"
            or saved.get("model_name") != "openai/gpt-oss-20b"
            or set(value) != {"policy_id", "version", "manifest_sha256", "provider_limits",
                              "max_tokens_per_execution", "activation", "confirmed_from",
                              "confirmed_at_utc"}
            or value["policy_id"] != GROQ_BUDGET_POLICY_ID
            or value["version"] != GROQ_BUDGET_VERSION
            or value["manifest_sha256"] != hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest()
            or value["max_tokens_per_execution"] != MAX_TOKENS_PER_EXECUTION
            or value["confirmed_from"] != "operator_groq_console"
            or not isinstance(value["confirmed_at_utc"], str)
            or not isinstance(limits, dict)
            or set(limits) != {"requests_per_minute", "requests_per_day",
                               "tokens_per_minute", "tokens_per_day"}
            or any(limits[key] != original[key] for key in (
                "requests_per_minute", "requests_per_day", "tokens_per_minute"))
            or type(limits["tokens_per_day"]) is not int
            or limits["tokens_per_day"] <= original["tokens_per_day"]
            or not isinstance(activation, dict)
            or set(activation) != {"attempts", "completed"}
            or any(type(number) is not int or number < 0 for number in activation.values())
            or activation["completed"] > activation["attempts"]):
        raise ValueError("Groq budget policy không khớp manifest hoặc cấu hình đã khóa.")
    return value


def prepare_groq_budget_policy(
    directory: Path, manifest: Mapping[str, Any], *, provider_tokens_per_day: int,
    attempts: int, completed: int,
) -> dict[str, Any]:
    """Tạo một lần sau khi operator đối chiếu Limits; cùng ID không được ghi đè."""
    path = groq_budget_path(directory)
    if path.exists():
        policy = load_groq_budget_policy(directory, manifest)
        if policy["provider_limits"]["tokens_per_day"] != provider_tokens_per_day:
            raise ValueError("Groq budget policy đã cố định TPD khác; không ghi đè.")
        return policy
    root = Path(directory)
    saved = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    original = saved.get("execution", {})
    if (saved != dict(manifest) or saved.get("run_id") != "full_v3_groq20b"
            or saved.get("provider") != "groq"
            or type(provider_tokens_per_day) is not int
            or provider_tokens_per_day <= original.get("tokens_per_day", 0)
            or any(type(number) is not int or number < 0 for number in (attempts, completed))
            or completed > attempts):
        raise ValueError("Chỉ tạo policy cho full_v3 với TPD Groq đã xác nhận cao hơn.")
    value = {
        "policy_id": GROQ_BUDGET_POLICY_ID, "version": GROQ_BUDGET_VERSION,
        "manifest_sha256": hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest(),
        "provider_limits": {
            "requests_per_minute": original["requests_per_minute"],
            "requests_per_day": original["requests_per_day"],
            "tokens_per_minute": original["tokens_per_minute"],
            "tokens_per_day": provider_tokens_per_day,
        },
        "max_tokens_per_execution": MAX_TOKENS_PER_EXECUTION,
        "activation": {"attempts": attempts, "completed": completed},
        "confirmed_from": "operator_groq_console",
        "confirmed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    _write_once(path, value)
    return load_groq_budget_policy(directory, manifest)


def transport_recovery_path(directory: Path) -> Path:
    return Path(directory) / "recovery_policies" / f"{TRANSPORT_RECOVERY_ID}.json"


def transport_recovery_sha256(directory: Path) -> str:
    return hashlib.sha256(transport_recovery_path(directory).read_bytes()).hexdigest()


def _transport_third_rows(directory: Path) -> dict[str, str]:
    """Khóa policy vào bốn lỗi transport ở attempt thứ ba, không dựa vào kết quả retrieval."""
    rows = {}
    for method, query_id in sorted(TRANSPORT_RECOVERY_PAIRS):
        path = Path(directory) / "attempt_results" / method / query_id / "03.json"
        row = json.loads(path.read_text(encoding="utf-8"))
        error = row.get("error") or {}
        if (row.get("retrieval_method") != method or row.get("query_id") != query_id
                or row.get("status") != "generation_error"
                or error.get("type") != "LLMUnavailable"
                or error.get("http_status") is not None):
            raise ValueError(f"{method}/{query_id} không có lỗi transport đủ điều kiện.")
        rows[f"{method}/{query_id}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return rows


def load_transport_recovery_policy(directory: Path, manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Policy bất biến chỉ mở thêm hai attempts cho bốn cặp được duyệt."""
    root = Path(directory)
    manifest_path = root / "manifest.json"
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    value = json.loads(transport_recovery_path(root).read_text(encoding="utf-8"))
    expected_pairs = [f"{method}/{query_id}" for method, query_id in sorted(TRANSPORT_RECOVERY_PAIRS)]
    activation = value.get("activation", {}) if isinstance(value, dict) else {}
    if (saved != dict(manifest) or saved.get("run_id") != "full_v3_groq20b"
            or saved.get("provider") != "groq"
            or saved.get("model_name") != "openai/gpt-oss-20b"
            or saved.get("execution", {}).get("max_attempts_per_pair") != 3
            or not isinstance(value, dict)
            or set(value) != {"policy_id", "version", "manifest_sha256", "pairs",
                              "max_attempts_per_pair", "activation"}
            or value["policy_id"] != TRANSPORT_RECOVERY_ID
            or value["version"] != TRANSPORT_RECOVERY_VERSION
            or value["manifest_sha256"] != hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            or value["pairs"] != expected_pairs
            or value["max_attempts_per_pair"] != TRANSPORT_RECOVERY_MAX_ATTEMPTS
            or not isinstance(activation, dict)
            or set(activation) != {"attempts", "completed", "third_result_sha256"}
            or type(activation["attempts"]) is not int or activation["attempts"] < 12
            or type(activation["completed"]) is not int or activation["completed"] < 0
            or activation["completed"] > activation["attempts"]
            or activation["third_result_sha256"] != _transport_third_rows(root)):
        raise ValueError("Groq transport recovery policy không khớp lịch sử đã khóa.")
    return value


def prepare_transport_recovery_policy(directory: Path, manifest: Mapping[str, Any], *,
                                      attempts: int, completed: int) -> dict[str, Any]:
    """Ghi policy một lần; không sửa manifest hoặc attempts đã có."""
    path = transport_recovery_path(directory)
    if path.exists():
        return load_transport_recovery_policy(directory, manifest)
    root = Path(directory)
    saved = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (saved != dict(manifest) or saved.get("run_id") != "full_v3_groq20b"
            or saved.get("provider") != "groq"
            or type(attempts) is not int or type(completed) is not int
            or attempts < 12 or completed < 0 or completed > attempts):
        raise ValueError("Không thể kích hoạt Groq transport recovery cho run này.")
    for method, query_id in TRANSPORT_RECOVERY_PAIRS:
        directory_for_pair = root / "attempts" / method / query_id
        if ([path.name for path in sorted(directory_for_pair.glob("*.json"))]
                != ["01.json", "02.json", "03.json"]):
            raise ValueError(f"{method}/{query_id} không có đúng ba attempts.")
    value = {
        "policy_id": TRANSPORT_RECOVERY_ID,
        "version": TRANSPORT_RECOVERY_VERSION,
        "manifest_sha256": hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest(),
        "pairs": [f"{method}/{query_id}" for method, query_id in sorted(TRANSPORT_RECOVERY_PAIRS)],
        "max_attempts_per_pair": TRANSPORT_RECOVERY_MAX_ATTEMPTS,
        "activation": {"attempts": attempts, "completed": completed,
                       "third_result_sha256": _transport_third_rows(root)},
    }
    _write_once(path, value)
    return load_transport_recovery_policy(root, manifest)
