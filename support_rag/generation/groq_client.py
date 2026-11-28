"""Groq Chat Completions adapter cho giao diện LLMClient hiện có."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from support_rag.generation.grounding import (
    GenerationResult, InvalidLLMResponse, LLMRateLimited, LLMTimeout, LLMUnavailable,
)


MODEL_ID = "openai/gpt-oss-20b"
BASE_URL = "https://api.groq.com/openai/v1"
MAX_COMPLETION_TOKENS = 512
RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
        "insufficient_context": {"type": "boolean"},
    },
    "required": ["answer", "sources", "insufficient_context"],
    "additionalProperties": False,
}


class GroqHTTPError(Exception):
    """Chỉ giữ mã HTTP và nhãn lỗi an toàn; không giữ response body hoặc credential."""

    def __init__(self, code: int, retry_after_seconds: float | None = None,
                 provider_error_type: str | None = None,
                 provider_error_hint: str | None = None) -> None:
        super().__init__(f"Groq HTTP {code}")
        self.code = code
        self.retry_after_seconds = retry_after_seconds
        self.provider_error_type = provider_error_type
        self.provider_error_hint = provider_error_hint


def _safe_error_labels(response: httpx.Response) -> tuple[str | None, str | None]:
    """Chỉ lưu nhãn cố định; thông báo lỗi có thể chứa lại prompt nên không ghi thô."""
    try:
        if len(response.content) > 8192:
            return None, None
        error = response.json().get("error")
        if not isinstance(error, dict):
            return None, None
        error_type = error.get("type")
        safe_type = (error_type if error_type in {
            "invalid_request_error", "permissions_error", "rate_limit_error",
            "authentication_error", "not_found_error",
        } else None)
        message = error.get("message")
        hint = ("schema_mismatch" if isinstance(message, str) and
                message.startswith("Generated JSON does not match the expected schema") else None)
        return safe_type, hint
    except (TypeError, ValueError, AttributeError):
        return None, None


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            return max(0.0, (date - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


class GroqClient:
    """Một generate tương ứng một HTTP attempt; runner quản lý retry và journal."""

    def __init__(self, api_key: str, *, model_name: str = MODEL_ID,
                 timeout_seconds: int = 30, http_client: httpx.Client | None = None) -> None:
        if not api_key.strip() or not model_name.strip() or timeout_seconds <= 0:
            raise ValueError("Groq key, model và timeout phải hợp lệ.")
        self.model_name = model_name
        self._client = http_client or httpx.Client(
            base_url=BASE_URL, timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def generate(self, system: str, user: str) -> GenerationResult:
        # GPT-OSS trả reasoning riêng; chỉ message.content mới là câu trả lời.
        payload = {
            "model": self.model_name,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0,
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "stream": False,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "supportrag_answer", "strict": True, "schema": RESPONSE_SCHEMA,
            }},
        }
        try:
            response = self._client.post("/chat/completions", json=payload)
        except httpx.TimeoutException as error:
            raise LLMTimeout("Groq request timed out.") from error
        except httpx.HTTPError as error:
            raise LLMUnavailable("Groq transport is unavailable.") from error
        if response.status_code >= 400:
            error_type, error_hint = _safe_error_labels(response)
            cause = GroqHTTPError(response.status_code,
                                  _retry_after_seconds(response.headers.get("retry-after")),
                                  error_type, error_hint)
            if response.status_code == 429:
                raise LLMRateLimited("Groq rate limit or quota has been reached.") from cause
            if response.status_code in (408, 504):
                raise LLMTimeout("Groq request timed out.") from cause
            raise LLMUnavailable("Groq model or service is unavailable.") from cause
        try:
            body = response.json()
            choice = body["choices"][0]
            content = choice["message"]["content"]
            usage = body.get("usage") or {}
            details = usage.get("completion_tokens_details") or {}
            if not isinstance(content, str) or not content.strip():
                raise InvalidLLMResponse("Groq returned no answer content.", code="GEN_OUTPUT_EMPTY")
            if choice.get("finish_reason") == "length":
                raise InvalidLLMResponse("Groq answer reached the output limit.", code="GEN_OUTPUT_TRUNCATED")
            return GenerationResult(content, usage.get("prompt_tokens"),
                                    usage.get("completion_tokens"),
                                    details.get("reasoning_tokens"))
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise InvalidLLMResponse("Groq response is malformed.", code="GEN_PROVIDER_RESPONSE_INVALID") from error

    def close(self) -> None:
        self._client.close()


def configured_groq_client() -> GroqClient | None:
    """Không tạo client khi key chưa được cấu hình."""
    key = os.environ.get("GROQ_API_KEY", "")
    if not key.strip():
        return None
    return GroqClient(key, model_name=os.environ.get("SUPPORTRAG_GROQ_MODEL", MODEL_ID),
                      timeout_seconds=int(os.environ.get("SUPPORTRAG_GROQ_TIMEOUT_SECONDS", "30")))
