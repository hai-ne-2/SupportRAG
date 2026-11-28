"""HTTP client nhỏ cho các endpoint Knowledge Base của FastAPI."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from urllib.parse import urlsplit

import httpx


DEFAULT_API_URL = "http://127.0.0.1:8000"
KB_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
VALIDATION_MESSAGES = {
    "GEN_JSON_INVALID": "Câu trả lời của model không phải JSON hợp lệ.",
    "GEN_FIELD_MISSING": "Câu trả lời của model thiếu trường bắt buộc.",
    "GEN_SCHEMA_INVALID": "Câu trả lời của model không đúng cấu trúc yêu cầu.",
    "GEN_ANSWER_TYPE_INVALID": "Nội dung câu trả lời không đúng kiểu văn bản.",
    "GEN_ANSWER_EMPTY": "Nội dung câu trả lời rỗng.",
    "GEN_CONTEXT_FLAG_INVALID": "Trạng thái thiếu thông tin của câu trả lời không hợp lệ.",
    "GEN_SOURCES_INVALID": "Danh sách nguồn của câu trả lời không hợp lệ.",
    "GEN_CITATION_INVALID": "Câu trả lời trích dẫn nguồn không có trong context được cung cấp.",
    "GEN_CITATION_MISSING": "Câu trả lời có nội dung nhưng thiếu nguồn trích dẫn.",
    "GEN_REFUSAL_INVALID": "Câu trả lời từ chối nhưng vẫn trích dẫn nguồn.",
    "GEN_OUTPUT_EMPTY": "Model không trả nội dung câu trả lời.",
    "GEN_OUTPUT_TRUNCATED": "Model dừng khi câu trả lời chưa hoàn tất.",
    "GEN_PROVIDER_RESPONSE_INVALID": "Phản hồi từ dịch vụ tạo câu trả lời không đúng cấu trúc.",
    "GEN_VALIDATION_UNKNOWN": "Câu trả lời không đạt kiểm tra định dạng hoặc nguồn.",
}


class BackendError(Exception):
    """Lỗi an toàn để hiển thị trên UI, không chứa URL hoặc credentials."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def api_base_url() -> str:
    """Frontend chỉ lấy địa chỉ backend từ môi trường của tiến trình Streamlit."""
    return os.environ.get("SUPPORTRAG_API_BASE_URL", DEFAULT_API_URL).rstrip("/")


class MeetingAPIClient:
    def __init__(self, base_url: str, *, http_client: httpx.Client | None = None) -> None:
        parsed = urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("SUPPORTRAG_API_BASE_URL phải là HTTP(S) URL không chứa credentials.")
        self.base_url = base_url.rstrip("/")
        self._client = http_client or httpx.Client()

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, *, timeout_seconds: float = 30, **kwargs):
        try:
            response = self._client.request(
                method, self.base_url + path,
                timeout=httpx.Timeout(timeout_seconds, connect=3.0), **kwargs,
            )
        except httpx.TimeoutException as error:
            raise BackendError("Backend không phản hồi kịp thời. Hãy kiểm tra trạng thái dịch vụ.") from error
        except httpx.RequestError as error:
            raise BackendError("Không kết nối được FastAPI. Hãy khởi động backend rồi thử lại.") from error
        if response.is_error:
            messages = {
                400: "Yêu cầu không hợp lệ.",
                403: "Chưa được phép gửi nội dung KB tới Groq. Kiểm tra cấu hình backend.",
                404: "Không tìm thấy Knowledge Base.",
                409: "Knowledge Base đang ở trạng thái không cho phép thao tác này.",
                413: "Tài liệu vượt giới hạn dung lượng.",
                422: "Dữ liệu không hợp lệ. Kiểm tra KB ID, file và câu hỏi.",
                429: "Groq đang giới hạn request. Hãy thử lại sau.",
                502: "Câu trả lời từ Groq không đạt kiểm tra định dạng hoặc citation.",
                503: "Backend hoặc dịch vụ tạo câu trả lời hiện chưa sẵn sàng.",
                504: "Yêu cầu tới dịch vụ tạo câu trả lời đã hết thời gian chờ.",
            }
            message = messages.get(response.status_code, "Backend gặp lỗi; hãy thử lại sau.")
            if response.status_code == 502:
                code = response.headers.get("X-Generation-Error-Code")
                if code in VALIDATION_MESSAGES:
                    message = f"{VALIDATION_MESSAGES[code]} (mã: {code})"
            raise BackendError(message,
                               response.status_code)
        try:
            return response.json()
        except ValueError as error:
            raise BackendError("Backend trả về dữ liệu không hợp lệ.") from error

    @staticmethod
    def _kb(value: object) -> dict:
        if not isinstance(value, dict) or not all(key in value for key in (
            "kb_id", "status", "managed", "documents", "error"
        )) or not isinstance(value.get("kb_id"), str) or not KB_ID.fullmatch(value["kb_id"]) or (
            value.get("status") not in {"CREATED", "UPLOADED", "BUILDING", "READY", "FAILED"}
        ) or not isinstance(value.get("managed"), bool) or not isinstance(value["documents"], list) or any(
            not isinstance(item, dict) or not isinstance(item.get("name"), str)
            or type(item.get("size_bytes")) is not int for item in value["documents"]
        ):
            raise BackendError("Backend trả về trạng thái KB không hợp lệ.")
        return value

    @staticmethod
    def _id(kb_id: str) -> str:
        if not isinstance(kb_id, str) or not KB_ID.fullmatch(kb_id):
            raise BackendError("KB ID không hợp lệ.")
        return kb_id

    def health(self) -> dict:
        value = self._request("GET", "/health", timeout_seconds=8)
        if not isinstance(value, dict) or value.get("status") != "ready":
            raise BackendError("Backend chưa sẵn sàng.")
        return value

    def list_kbs(self) -> list[dict]:
        value = self._request("GET", "/knowledge-bases", timeout_seconds=8)
        if not isinstance(value, list):
            raise BackendError("Backend trả về danh sách KB không hợp lệ.")
        return [self._kb(item) for item in value]

    def get_kb(self, kb_id: str) -> dict:
        return self._kb(self._request("GET", f"/knowledge-bases/{self._id(kb_id)}", timeout_seconds=8))

    def create_kb(self, kb_id: str) -> dict:
        return self._kb(self._request("POST", "/knowledge-bases", json={"kb_id": self._id(kb_id)}))

    def upload(self, kb_id: str, files: Sequence[tuple[str, bytes]]) -> dict:
        if not files:
            raise BackendError("Hãy chọn ít nhất một tài liệu.")
        payload = [("files", (name, content, "application/octet-stream")) for name, content in files]
        return self._kb(self._request("POST", f"/knowledge-bases/{self._id(kb_id)}/documents",
                                      files=payload, timeout_seconds=90))

    def build(self, kb_id: str) -> dict:
        return self._kb(self._request("POST", f"/knowledge-bases/{self._id(kb_id)}/build",
                                      timeout_seconds=600))

    def answer(self, kb_id: str, query: str, method: str = "hybrid", top_k: int = 5) -> dict:
        self._id(kb_id)
        if not isinstance(query, str) or not query.strip() or len(query.encode("utf-8")) > 1000:
            raise BackendError("Câu hỏi phải có nội dung và tối đa 1.000 bytes UTF-8.")
        if method not in {"bm25", "dense", "hybrid", "reranker"} or type(top_k) is not int or not 1 <= top_k <= 10:
            raise BackendError("Phương pháp tìm kiếm hoặc Top-K không hợp lệ.")
        value = self._request("POST", f"/knowledge-bases/{kb_id}/answer",
                              json={"query": query, "method": method, "top_k": top_k},
                              timeout_seconds=120)
        if not isinstance(value, dict) or not isinstance(value.get("answer"), str) or not isinstance(
            value.get("citations"), list
        ) or not isinstance(value.get("retrieved_chunks"), list) or value.get("kb_id") != kb_id or (
            value.get("method") != method
        ):
            raise BackendError("Backend trả về câu trả lời không hợp lệ.")
        if not isinstance(value.get("insufficient_information"), bool):
            raise BackendError("Backend trả về trạng thái bằng chứng không hợp lệ.")
        prompt_ids = value.get("prompt_chunk_ids")
        if not isinstance(prompt_ids, list) or any(not isinstance(item, str) for item in prompt_ids):
            raise BackendError("Backend trả về danh sách context không hợp lệ.")
        for citation in value["citations"]:
            if not isinstance(citation, dict) or not all(
                isinstance(citation.get(key), str) for key in ("chunk_id", "source_path", "text")
            ) or citation["chunk_id"] not in prompt_ids:
                raise BackendError("Backend trả về citation không hợp lệ.")
        if any(not isinstance(chunk, dict) or not all(
            isinstance(chunk.get(key), str) for key in ("chunk_id", "source_path", "text")
        ) for chunk in value["retrieved_chunks"]):
            raise BackendError("Backend trả về chunk không hợp lệ.")
        return value
