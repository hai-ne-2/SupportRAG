"""M9.4: HTTP client, session state và Streamlit chạy với backend giả."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from frontend.api_client import BackendError, MeetingAPIClient
from frontend.state import clear_history, history_for, record_answer, select_kb


KB = {"kb_id": "meeting_full", "status": "READY", "error": None, "managed": False,
      "documents": [{"name": "notes.md", "size_bytes": 42}]}
ANSWER = {"kb_id": "meeting_full", "method": "reranker", "answer": "Nam đề xuất PgBouncer.",
          "citations": [{"chunk_id": "chunk-1", "source_path": "notes.md", "text": "Nam đề xuất PgBouncer.",
                         "page_numbers": []}], "retrieved_chunks": [], "prompt_chunk_ids": ["chunk-1"],
          "insufficient_information": False,
          "retrieval_time_ms": 10.0, "generation_time_ms": 20.0, "total_time_ms": 30.0}


def test_http_client_contract_and_multipart():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ready", "kb_id": "meeting_full"})
        if request.url.path == "/knowledge-bases" and request.method == "GET":
            return httpx.Response(200, json=[KB])
        if request.url.path == "/knowledge-bases" and request.method == "POST":
            assert json.loads(request.content)["kb_id"] == "new_kb"
            return httpx.Response(201, json={**KB, "kb_id": "new_kb", "managed": True})
        if request.url.path.endswith("/documents"):
            assert b"sample.md" in request.content and b"Noi dung" in request.content
            return httpx.Response(200, json={**KB, "kb_id": "new_kb", "status": "UPLOADED", "managed": True})
        if request.url.path.endswith("/build"):
            return httpx.Response(200, json={**KB, "kb_id": "new_kb", "managed": True})
        if request.url.path.endswith("/answer"):
            assert json.loads(request.content) == {"query": "Ai?", "method": "reranker", "top_k": 5}
            return httpx.Response(200, json=ANSWER)
        return httpx.Response(200, json=KB)

    transport = httpx.MockTransport(handler)
    client = MeetingAPIClient("http://127.0.0.1:8000", http_client=httpx.Client(transport=transport))
    assert client.health()["status"] == "ready"
    assert client.list_kbs()[0]["kb_id"] == "meeting_full"
    assert client.get_kb("meeting_full")["status"] == "READY"
    assert client.create_kb("new_kb")["managed"] is True
    assert client.upload("new_kb", [("sample.md", b"Noi dung")])["status"] == "UPLOADED"
    assert client.build("new_kb")["status"] == "READY"
    assert client.answer("meeting_full", "Ai?", "reranker")["citations"][0]["source_path"] == "notes.md"
    assert len(calls) == 7
    client.close()


@pytest.mark.parametrize("status,message", [
    (403, "Groq"), (404, "Không tìm thấy"), (409, "trạng thái"),
    (429, "giới hạn"), (502, "citation"), (503, "chưa sẵn sàng"), (504, "thời gian"),
])
def test_http_errors_are_safe(status, message):
    client = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, text="/private/secret key=abcd"))
    ))
    with pytest.raises(BackendError, match=message) as error:
        client.list_kbs()
    assert error.value.status_code == status
    assert "/private" not in str(error.value)
    client.close()


@pytest.mark.parametrize("code,expected", [
    ("GEN_JSON_INVALID", "JSON"),
    ("GEN_FIELD_MISSING", "thiếu trường"),
    ("GEN_ANSWER_TYPE_INVALID", "kiểu văn bản"),
    ("GEN_ANSWER_EMPTY", "rỗng"),
    ("GEN_CONTEXT_FLAG_INVALID", "Trạng thái thiếu thông tin"),
    ("GEN_CITATION_INVALID", "nguồn"),
    ("GEN_REFUSAL_INVALID", "từ chối"),
    ("GEN_OUTPUT_EMPTY", "không trả"),
    ("GEN_OUTPUT_TRUNCATED", "chưa hoàn tất"),
])
def test_validation_code_is_friendly_and_unknown_code_is_ignored(code, expected):
    client = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(502, headers={
            "X-Generation-Error-Code": code,
        }, text="PRIVATE_MODEL_CONTENT"))
    ))
    with pytest.raises(BackendError, match=expected) as raised:
        client.list_kbs()
    assert code in str(raised.value) and "PRIVATE_MODEL_CONTENT" not in str(raised.value)
    client.close()
    unknown = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(502, headers={
            "X-Generation-Error-Code": "PRIVATE_MODEL_CONTENT",
        }))
    ))
    with pytest.raises(BackendError, match="citation") as raised:
        unknown.list_kbs()
    assert "PRIVATE_MODEL_CONTENT" not in str(raised.value)
    unknown.close()


def test_connection_timeout_and_invalid_response():
    def timeout(_: httpx.Request):
        raise httpx.ConnectTimeout("private connection URL")

    client = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
        transport=httpx.MockTransport(timeout)
    ))
    with pytest.raises(BackendError, match="không phản hồi"):
        client.health()
    client.close()
    client = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text="not json"))
    ))
    with pytest.raises(BackendError, match="không hợp lệ"):
        client.list_kbs()
    client.close()
    with pytest.raises(ValueError, match="không chứa credentials"):
        MeetingAPIClient("http://user:secret@localhost:8000")


def test_malformed_answer_and_unknown_citation_are_rejected():
    for response in (
        {**ANSWER, "retrieved_chunks": ["broken"]},
        {**ANSWER, "citations": [{**ANSWER["citations"][0], "chunk_id": "not-in-prompt"}]},
    ):
        client = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
        ))
        with pytest.raises(BackendError, match="không hợp lệ"):
            client.answer("meeting_full", "Ai?", "reranker")
        client.close()
    client = MeetingAPIClient("http://localhost:8000", http_client=httpx.Client(
        transport=httpx.MockTransport(lambda _: pytest.fail("KB ID sai không được gửi request"))
    ))
    with pytest.raises(BackendError, match="KB ID"):
        client.get_kb("../secret")
    client.close()


def test_session_history_isolated_and_clear_only_current_kb():
    state = {}
    select_kb(state, "meeting_full")
    record_answer(state, "meeting_full", "Ai?", ANSWER)
    select_kb(state, "other")
    assert history_for(state, "other") == []
    record_answer(state, "other", "Khác?", {**ANSWER, "answer": "Khác."})
    assert len(history_for(state, "meeting_full")) == 2
    clear_history(state, "other")
    assert history_for(state, "other") == []
    assert history_for(state, "meeting_full")[1]["content"] == ANSWER["answer"]


def test_streamlit_rerun_sends_one_answer_and_switches_kb(monkeypatch):
    import frontend.api_client as api_module

    class FakeClient:
        answers = []

        def __init__(self, base_url):
            pass

        def health(self):
            return {"status": "ready"}

        def list_kbs(self):
            return [KB, {**KB, "kb_id": "other", "managed": True}]

        def answer(self, kb_id, query, method, top_k):
            self.answers.append((kb_id, query, method, top_k))
            return {**ANSWER, "kb_id": kb_id, "method": method}

        def close(self):
            pass

    monkeypatch.setattr(api_module, "MeetingAPIClient", FakeClient)
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "frontend/app.py", default_timeout=10).run()
    assert not at.exception and at.session_state["selected_kb"] == "meeting_full"
    at.chat_input[0].set_value("Ai đề xuất?").run()
    assert not at.exception and FakeClient.answers == [("meeting_full", "Ai đề xuất?", "hybrid", 5)]
    at.run()
    assert len(FakeClient.answers) == 1  # rerun thường không gửi lại câu hỏi.
    at.get_by_key("kb_picker").select("other").run()
    assert at.session_state["selected_kb"] == "other"
    assert len(at.session_state["kb_histories"]["meeting_full"]) == 2
    assert at.session_state["kb_histories"]["other"] == []


def test_streamlit_backend_unavailable_is_displayed(monkeypatch):
    import frontend.api_client as api_module

    class OfflineClient:
        def __init__(self, base_url):
            pass

        def health(self):
            raise BackendError("Không kết nối được FastAPI.")

        def close(self):
            pass

    monkeypatch.setattr(api_module, "MeetingAPIClient", OfflineClient)
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "frontend/app.py", default_timeout=10).run()
    assert not at.exception
    assert any("Không kết nối" in item.value for item in at.error)


def test_streamlit_unready_kb_does_not_offer_chat(monkeypatch):
    import frontend.api_client as api_module

    class NotReadyClient:
        def __init__(self, base_url):
            pass

        def health(self):
            return {"status": "ready"}

        def list_kbs(self):
            return [{**KB, "kb_id": "new_kb", "status": "UPLOADED", "managed": True}]

        def close(self):
            pass

    monkeypatch.setattr(api_module, "MeetingAPIClient", NotReadyClient)
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "frontend/app.py", default_timeout=10).run()
    assert not at.exception and len(at.chat_input) == 0
    assert any("UPLOADED" in item.value for item in at.info)


def test_streamlit_llm_error_keeps_history_clean(monkeypatch):
    import frontend.api_client as api_module

    class ErrorClient:
        def __init__(self, base_url):
            pass

        def health(self):
            return {"status": "ready"}

        def list_kbs(self):
            return [KB]

        def answer(self, *args, **kwargs):
            raise BackendError("Groq đang tạm thời không sẵn sàng.", 503)

        def close(self):
            pass

    monkeypatch.setattr(api_module, "MeetingAPIClient", ErrorClient)
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "frontend/app.py", default_timeout=10).run()
    at.chat_input[0].set_value("Ai đề xuất?").run()
    assert not at.exception
    assert any("Groq" in item.value for item in at.error)
    assert at.session_state["kb_histories"]["meeting_full"] == []


def test_streamlit_shows_validation_code_from_backend(monkeypatch):
    import frontend.api_client as api_module

    def handler(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ready"})
        if request.url.path == "/knowledge-bases":
            return httpx.Response(200, json=[KB])
        return httpx.Response(502, headers={"X-Generation-Error-Code": "GEN_REFUSAL_INVALID"})

    def make_client(base_url):
        return MeetingAPIClient(base_url, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    monkeypatch.setattr(api_module, "MeetingAPIClient", make_client)
    at = AppTest.from_file(Path(__file__).resolve().parents[1] / "frontend/app.py", default_timeout=10).run()
    at.chat_input[0].set_value("Câu hỏi thử").run()
    assert not at.exception
    assert any("GEN_REFUSAL_INVALID" in item.value and "từ chối" in item.value for item in at.error)
    assert at.session_state["kb_histories"]["meeting_full"] == []
