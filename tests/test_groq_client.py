"""Groq adapter và .env được thử hoàn toàn offline."""

from __future__ import annotations

import json
import os

import httpx
import pytest

from support_rag.core.config import load_project_env
from support_rag.generation.groq_client import GroqClient
from support_rag.generation.grounding import InvalidLLMResponse, LLMRateLimited, LLMUnavailable
from support_rag.services import answer as answer_module
from support_rag.services.answer import default_kb_answer_factory


def client_for(handler):
    transport = httpx.MockTransport(handler)
    return GroqClient("fake-key", http_client=httpx.Client(
        transport=transport, base_url="https://api.groq.com/openai/v1"))


def test_groq_uses_existing_prompt_and_reads_content_not_reasoning():
    seen = []
    def handler(request):
        payload = json.loads(request.content)
        seen.append((str(request.url), payload))
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"answer":"Có","sources":["doc-1"],"insufficient_context":false}',
                                     "reasoning": "internal"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 23, "completion_tokens": 12,
                      "completion_tokens_details": {"reasoning_tokens": 4}},
        })
    client = client_for(handler)
    result = client.generate("system", "user")
    assert result.text.startswith('{"answer":"Có"')
    assert (result.input_tokens, result.output_tokens, result.thought_tokens) == (23, 12, 4)
    url, payload = seen[0]
    assert url.endswith("/openai/v1/chat/completions")
    assert payload["model"] == "openai/gpt-oss-20b"
    assert payload["messages"] == [{"role": "system", "content": "system"},
                                   {"role": "user", "content": "user"}]
    assert payload["temperature"] == 0 and payload["max_completion_tokens"] == 512
    assert payload["include_reasoning"] is False
    assert payload["response_format"]["json_schema"]["strict"] is True
    client.close()


def test_groq_rejects_reasoning_only_response():
    client = client_for(lambda _: httpx.Response(200, json={
        "choices": [{"message": {"content": None, "reasoning": "thinking"},
                     "finish_reason": "length"}]}))
    with pytest.raises(InvalidLLMResponse, match="no answer content"):
        client.generate("system", "user")
    client.close()


@pytest.mark.parametrize("choice,code", [
    ({"message": {"content": None}, "finish_reason": "length"}, "GEN_OUTPUT_EMPTY"),
    ({"message": {"content": "{}"}, "finish_reason": "length"}, "GEN_OUTPUT_TRUNCATED"),
    ({"message": {}, "finish_reason": "stop"}, "GEN_PROVIDER_RESPONSE_INVALID"),
])
def test_groq_validation_codes(choice, code):
    client = client_for(lambda _: httpx.Response(200, json={"choices": [choice]}))
    with pytest.raises(InvalidLLMResponse) as raised:
        client.generate("system", "user")
    assert raised.value.code == code
    client.close()


def test_groq_429_preserves_retry_after_without_body():
    client = client_for(lambda _: httpx.Response(429, headers={"Retry-After": "13"},
                                                   json={"error": "private"}))
    with pytest.raises(LLMRateLimited) as raised:
        client.generate("system", "user")
    assert raised.value.__cause__.code == 429
    assert raised.value.__cause__.retry_after_seconds == 13
    assert "private" not in str(raised.value)
    client.close()


def test_groq_400_records_only_fixed_safe_labels():
    secret = "private-key-and-prompt-content"
    client = client_for(lambda _: httpx.Response(400, json={"error": {
        "type": "invalid_request_error",
        "message": "Generated JSON does not match the expected schema. " + secret,
    }}))
    with pytest.raises(LLMUnavailable) as raised:
        client.generate("system", "user")
    cause = raised.value.__cause__
    assert cause.code == 400
    assert cause.provider_error_type == "invalid_request_error"
    assert cause.provider_error_hint == "schema_mismatch"
    assert secret not in str(cause) and secret not in repr(vars(cause))
    client.close()


def test_groq_transport_failure_has_no_http_status():
    def disconnected(request):
        raise httpx.ConnectError("synthetic connection failure", request=request)

    client = client_for(disconnected)
    with pytest.raises(LLMUnavailable) as raised:
        client.generate("system", "user")
    assert isinstance(raised.value.__cause__, httpx.ConnectError)
    assert not hasattr(raised.value.__cause__, "code")
    client.close()


def test_env_loader_only_loads_allowed_keys_and_preserves_process_values(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text('GROQ_API_KEY="sample-secret"\nSUPPORTRAG_ALLOW_KB_TO_GROQ=1\nUNRELATED=unsafe\n',
                        encoding="utf-8")
    monkeypatch.setenv("GROQ_API_KEY", "existing")
    monkeypatch.delenv("SUPPORTRAG_ALLOW_KB_TO_GROQ", raising=False)
    monkeypatch.delenv("UNRELATED", raising=False)
    load_project_env(env_file)
    assert os.environ["GROQ_API_KEY"] == "existing"
    assert os.environ["SUPPORTRAG_ALLOW_KB_TO_GROQ"] == "1"
    assert "UNRELATED" not in os.environ


def test_groq_kb_requires_its_own_permission(monkeypatch):
    monkeypatch.setenv("SUPPORTRAG_ALLOW_KB_TO_GROQ", "0")
    answer = type("Answer", (), {"llm": GroqClient("fake-key")})()
    try:
        service = default_kb_answer_factory(object(), answer)
        assert service.allow_external_context is False
        monkeypatch.setenv("SUPPORTRAG_ALLOW_KB_TO_GROQ", "1")
        assert default_kb_answer_factory(object(), answer).allow_external_context is True
    finally:
        answer.llm.close()


def test_api_factory_can_select_groq_without_enabling_csconda(monkeypatch):
    monkeypatch.setattr(answer_module, "load_project_env", lambda: None)
    monkeypatch.setenv("SUPPORTRAG_LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "fake-key")
    service = answer_module.default_answer_factory(object())
    try:
        assert isinstance(service.llm, GroqClient)
        assert service.allow_external_context is False
    finally:
        service.llm.close()


def test_old_provider_configuration_is_rejected(monkeypatch):
    monkeypatch.setenv("SUPPORTRAG_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(ValueError, match="chỉ hỗ trợ groq"):
        answer_module.default_answer_factory(object())
    with pytest.raises(ValueError, match="chỉ hỗ trợ groq"):
        default_kb_answer_factory(object(), None)


def test_kb_defaults_to_groq_without_provider_flag(monkeypatch):
    monkeypatch.delenv("SUPPORTRAG_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "fake-key")
    monkeypatch.setenv("SUPPORTRAG_ALLOW_KB_TO_GROQ", "0")
    service = default_kb_answer_factory(object(), None)
    try:
        assert isinstance(service.llm, GroqClient)
        assert service.allow_external_context is False
    finally:
        service.llm.close()
