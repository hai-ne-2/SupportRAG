"""Các request và response schema công khai của Retrieval API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class KnowledgeBaseCreateRequest(BaseModel):
    kb_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")


class UploadedDocument(BaseModel):
    name: str
    size_bytes: int


class KnowledgeBaseStatusResponse(BaseModel):
    kb_id: str
    status: Literal["CREATED", "UPLOADED", "BUILDING", "READY", "FAILED"]
    error: str | None
    managed: bool
    documents: list[UploadedDocument]


class SearchRequest(BaseModel):
    query: str
    mode: Literal["fast", "quality"] = "fast"
    top_k: int = Field(default=10, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def query_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must contain non-whitespace text")
        return value


class SearchResult(BaseModel):
    rank: int
    doc_id: str
    text: str
    score: float


class SearchResponse(BaseModel):
    query: str
    mode: Literal["fast", "quality"]
    score_type: Literal["rrf", "cross_encoder_logit"]
    candidate_count: int
    truncated_pairs: int
    results: list[SearchResult]
    timings_ms: dict[str, float]


class KnowledgeBaseSearchRequest(BaseModel):
    query: str
    method: Literal["bm25", "dense", "hybrid", "reranker"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def query_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must contain non-whitespace text")
        return value


class KnowledgeBaseSearchResult(BaseModel):
    chunk_id: str
    text: str
    score: float
    rank: int
    document_id: str
    source_path: str
    page_numbers: list[int]
    page_start: int | None
    page_end: int | None
    chunk_index: int


class KnowledgeBaseSearchResponse(BaseModel):
    kb_id: str
    query: str
    method: Literal["bm25", "dense", "hybrid", "reranker"]
    results: list[KnowledgeBaseSearchResult]
    score_type: Literal["bm25", "cosine", "rrf", "cross_encoder_logit"]
    candidate_count: int
    truncated_pairs: int
    total_time_ms: float


class KnowledgeBaseAnswerRequest(KnowledgeBaseSearchRequest):
    top_k: int = Field(default=3, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def query_fits_prompt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 1000:
            raise ValueError("query must be at most 1,000 UTF-8 bytes for generation")
        return value


class KnowledgeBaseCitationResult(BaseModel):
    citation_id: str
    chunk_id: str
    document_id: str
    source_path: str
    page_numbers: list[int]
    page_start: int | None
    page_end: int | None
    text: str


class KnowledgeBaseAnswerResponse(BaseModel):
    kb_id: str
    query: str
    method: Literal["bm25", "dense", "hybrid", "reranker"]
    answer: str
    citations: list[KnowledgeBaseCitationResult]
    retrieved_chunks: list[KnowledgeBaseSearchResult]
    prompt_chunk_ids: list[str]
    score_type: Literal["bm25", "cosine", "rrf", "cross_encoder_logit"]
    candidate_count: int
    truncated_pairs: int
    model_name: str
    input_tokens: int | None
    output_tokens: int | None
    thought_tokens: int | None
    retrieval_time_ms: float
    generation_time_ms: float
    total_time_ms: float
    insufficient_information: bool
    context_truncated: bool
    truncated_chunk_ids: list[str]
    omitted_chunk_ids: list[str]


class AnswerRequest(SearchRequest):
    top_k: int = Field(default=3, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def query_fits_prompt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 1000:
            raise ValueError("query must be at most 1,000 UTF-8 bytes for generation")
        return value


class AnswerResponse(BaseModel):
    query: str
    mode: Literal["fast", "quality"]
    answer: str
    sources: list[str]
    retrieved_documents: list[SearchResult]
    model_name: str
    input_tokens: int | None
    output_tokens: int | None
    thought_tokens: int | None
    retrieval_time_ms: float
    generation_time_ms: float
    total_time_ms: float
    insufficient_information: bool
    context_truncated: bool
    truncated_document_ids: list[str]
    omitted_document_ids: list[str]
