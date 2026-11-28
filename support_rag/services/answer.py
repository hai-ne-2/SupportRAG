"""Điều phối Retrieval và Generation, giữ chốt chặn dữ liệu gated."""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from support_rag.core.models import SearchHit, SearchMode, SearchOutput
from support_rag.generation.groq_client import configured_groq_client
from support_rag.core.config import load_project_env
from support_rag.generation.grounding import (
    INSUFFICIENT_ANSWER,
    DOC_ID_PATTERN,
    KB_DOC_ID_PATTERN,
    KB_SYSTEM_INSTRUCTION,
    GenerationResult,
    InvalidLLMResponse,
    LLMClient,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    Prompt,
    build_prompt,
    parse_llm_answer,
)
from support_rag.services.resources import KnowledgeBaseServiceManager
from support_rag.services.retrieval import KnowledgeBaseHit, KnowledgeBaseSearchOutput, OnlineRetrievalService


class ExternalContextBlocked(Exception):
    """Chưa bật quyền gửi context gated tới dịch vụ ngoài."""


@dataclass(frozen=True)
class AnswerOutput:
    retrieval: SearchOutput
    answer: str
    sources: tuple[str, ...]
    model_name: str
    input_tokens: int | None
    output_tokens: int | None
    thought_tokens: int | None
    retrieval_time_ms: float
    generation_time_ms: float
    total_time_ms: float
    insufficient_information: bool
    context_truncated: bool
    truncated_document_ids: tuple[str, ...]
    omitted_document_ids: tuple[str, ...]


@dataclass(frozen=True)
class KnowledgeBaseCitation:
    citation_id: str
    chunk_id: str
    document_id: str
    source_path: str
    page_numbers: tuple[int, ...]
    page_start: int | None
    page_end: int | None
    text: str


@dataclass(frozen=True)
class KnowledgeBaseAnswerOutput:
    retrieval: KnowledgeBaseSearchOutput
    answer: str
    citations: tuple[KnowledgeBaseCitation, ...]
    model_name: str
    input_tokens: int | None
    output_tokens: int | None
    thought_tokens: int | None
    retrieval_time_ms: float
    generation_time_ms: float
    total_time_ms: float
    insufficient_information: bool
    context_truncated: bool
    prompt_chunk_ids: tuple[str, ...]
    truncated_chunk_ids: tuple[str, ...]
    omitted_chunk_ids: tuple[str, ...]


def _require_groq_provider() -> None:
    """Từ chối cấu hình provider cũ thay vì âm thầm đổi model."""
    if os.environ.get("SUPPORTRAG_LLM_PROVIDER", "groq") != "groq":
        raise ValueError("SUPPORTRAG_LLM_PROVIDER chỉ hỗ trợ groq.")


def default_answer_factory(retrieval: OnlineRetrievalService) -> AnswerService | None:
    """Giữ đường API cũ bị chặn gửi corpus gated ra ngoài."""
    load_project_env()
    _require_groq_provider()
    client = configured_groq_client()
    return (
        AnswerService(
            retrieval,
            client,
            allow_external_context=False,
        )
        if client is not None else None
    )


class AnswerService:
    """Ghép kết quả Retrieval với LLM và kiểm tra nguồn trước khi trả lời."""

    def __init__(
        self,
        retrieval: OnlineRetrievalService,
        llm: LLMClient,
        *,
        allow_external_context: bool = False,
        prompt_builder: Callable[[str, SearchOutput], Prompt] = build_prompt,
        answer_id_pattern: re.Pattern[str] = DOC_ID_PATTERN,
    ) -> None:
        self.retrieval = retrieval
        self.llm = llm
        self.allow_external_context = allow_external_context
        self.prompt_builder = prompt_builder
        self.answer_id_pattern = answer_id_pattern

    def answer(self, query: str, mode: SearchMode = "fast", top_k: int = 3) -> AnswerOutput:
        # Chặn trước Retrieval để không vô tình đưa context CSConDa ra ngoài.
        if not self.allow_external_context:
            raise ExternalContextBlocked("Sending CSConDa context to external LLM is disabled by default.")
        started = time.perf_counter()
        retrieval = self.retrieval.search(query, mode, top_k)
        retrieval_ms = (time.perf_counter() - started) * 1000
        prompt = self.prompt_builder(query, retrieval)
        generation_ms = 0.0
        if prompt.included_doc_ids:
            generation_started = time.perf_counter()
            try:
                generated = self.llm.generate(prompt.system, prompt.user)
            finally:
                generation_ms = (time.perf_counter() - generation_started) * 1000
            if isinstance(generated, GenerationResult):
                raw = generated.text
                input_tokens, output_tokens, thought_tokens = (
                    generated.input_tokens, generated.output_tokens, generated.thought_tokens
                )
            else:
                raw = generated
                input_tokens = output_tokens = None
                thought_tokens = None
            answer, sources, insufficient = parse_llm_answer(
                raw, prompt.included_doc_ids, answer_id_pattern=self.answer_id_pattern,
            )
        else:
            answer, sources, insufficient = INSUFFICIENT_ANSWER, (), True
            input_tokens = output_tokens = None
            thought_tokens = None
        return AnswerOutput(
            retrieval=retrieval,
            answer=answer,
            sources=sources,
            model_name=self.llm.model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thought_tokens=thought_tokens,
            retrieval_time_ms=retrieval_ms,
            generation_time_ms=generation_ms,
            total_time_ms=(time.perf_counter() - started) * 1000,
            insufficient_information=insufficient,
            context_truncated=bool(prompt.truncated_doc_ids or prompt.omitted_doc_ids),
            truncated_document_ids=prompt.truncated_doc_ids,
            omitted_document_ids=prompt.omitted_doc_ids,
        )


class _KnowledgeBaseSearchAdapter:
    """Đổi KB hits sang SearchOutput để dùng nguyên pipeline Generation M6."""

    def __init__(self, manager: KnowledgeBaseServiceManager, kb_id: str, method: str) -> None:
        self.manager, self.kb_id, self.method = manager, kb_id, method
        self.retrieval: KnowledgeBaseSearchOutput | None = None
        self.prompt: Prompt | None = None

    def search(self, query: str, mode: SearchMode = "fast", top_k: int = 3) -> SearchOutput:
        if mode != "fast":
            raise ValueError("KB adapter chỉ dùng mode nội bộ fast.")
        result = self.manager.search(self.kb_id, query, self.method, top_k)
        if result.kb_id != self.kb_id or result.query != query:
            raise ValueError("KB retrieval không khớp yêu cầu.")
        ids = [hit.chunk_id for hit in result.results]
        if len(ids) != len(set(ids)) or any(hit.rank != rank for rank, hit in enumerate(result.results, 1)):
            raise ValueError("KB retrieval trả ID hoặc rank không hợp lệ.")
        self.retrieval = result
        return SearchOutput(
            query, "fast",
            tuple(SearchHit(hit.rank, hit.chunk_id, hit.text, hit.score) for hit in result.results),
            result.score_type, result.candidate_count, result.truncated_pairs,
            {"total": result.total_time_ms},
        )

    def build_prompt(self, query: str, retrieval: SearchOutput) -> Prompt:
        if self.retrieval is None:
            raise ValueError("KB retrieval chưa hoàn thành.")
        metadata = {
            hit.chunk_id: {
                "chunk_id": hit.chunk_id,
                "document_id": hit.document_id,
                "source_path": hit.source_path,
                "page_numbers": list(hit.page_numbers),
                "page_start": hit.page_start,
                "page_end": hit.page_end,
            }
            for hit in self.retrieval.results
        }
        # Metadata nguồn làm KB prompt lớn hơn M6; vẫn giữ trần 8 KiB cho user message.
        self.prompt = build_prompt(
            query, retrieval, max_prompt_bytes=8192,
            document_metadata=metadata, system_instruction=KB_SYSTEM_INSTRUCTION,
        )
        return self.prompt


class KnowledgeBaseAnswerService:
    """Dùng KB retrieval và Generation M6; chỉ trả citation từ prompt thực tế."""

    def __init__(
        self, manager: KnowledgeBaseServiceManager, llm: LLMClient, *, allow_external_context: bool = False,
    ) -> None:
        self.manager = manager
        self.llm = llm
        self.allow_external_context = allow_external_context

    def answer(
        self, kb_id: str, query: str, method: str = "hybrid", top_k: int = 3,
    ) -> KnowledgeBaseAnswerOutput:
        if not self.allow_external_context:
            raise ExternalContextBlocked("Sending Knowledge Base context to Groq requires explicit opt-in.")
        adapter = _KnowledgeBaseSearchAdapter(self.manager, kb_id, method)
        result = AnswerService(
            adapter, self.llm, allow_external_context=True, prompt_builder=adapter.build_prompt,
            answer_id_pattern=KB_DOC_ID_PATTERN,
        ).answer(query, "fast", top_k)
        retrieval = adapter.retrieval
        if retrieval is None or adapter.prompt is None:
            raise RuntimeError("KB retrieval/prompt không có kết quả.")
        by_id: dict[str, KnowledgeBaseHit] = {hit.chunk_id: hit for hit in retrieval.results}
        prompt_text = {
            document["doc_id"]: document["text"]
            for document in json.loads(adapter.prompt.user)["documents"]
        }
        citations = tuple(
            KnowledgeBaseCitation(
                citation_id=source, chunk_id=source, document_id=by_id[source].document_id,
                source_path=by_id[source].source_path, page_numbers=by_id[source].page_numbers,
                page_start=by_id[source].page_start, page_end=by_id[source].page_end,
                # Chỉ hiển thị đoạn model thực sự nhận; retrieved_chunks giữ bản đầy đủ.
                text=prompt_text[source],
            )
            for source in result.sources
        )
        return KnowledgeBaseAnswerOutput(
            retrieval, result.answer, citations, result.model_name,
            result.input_tokens, result.output_tokens, result.thought_tokens,
            result.retrieval_time_ms, result.generation_time_ms, result.total_time_ms,
            result.insufficient_information, result.context_truncated,
            adapter.prompt.included_doc_ids,
            result.truncated_document_ids, result.omitted_document_ids,
        )


def default_kb_answer_factory(
    manager: KnowledgeBaseServiceManager, answer_service: AnswerService | None,
) -> KnowledgeBaseAnswerService | None:
    """KB-first tạo client local cấu hình; không gửi request khi khởi động."""
    load_project_env()
    _require_groq_provider()
    if answer_service is None:
        client = configured_groq_client()
        if client is None:
            return None
    else:
        client = answer_service.llm
    return KnowledgeBaseAnswerService(
        manager, client,
        allow_external_context=os.environ.get("SUPPORTRAG_ALLOW_KB_TO_GROQ") == "1",
    )
