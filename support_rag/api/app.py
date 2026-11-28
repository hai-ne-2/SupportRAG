"""HTTP endpoints và lifespan của SupportRAG."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Path, UploadFile
from sqlalchemy.exc import SQLAlchemyError

from support_rag.api.schemas import (
    AnswerRequest,
    AnswerResponse,
    KnowledgeBaseAnswerRequest,
    KnowledgeBaseAnswerResponse,
    KnowledgeBaseCitationResult,
    KnowledgeBaseSearchRequest,
    KnowledgeBaseSearchResponse,
    KnowledgeBaseSearchResult,
    KnowledgeBaseCreateRequest,
    KnowledgeBaseStatusResponse,
    SearchRequest,
    SearchResponse,
    SearchResult,
)

from support_rag.services.retrieval import OnlineRetrievalService
from support_rag.services.kb_management import (
    KBConflictError, KBMissingError, KBNotReadyError,
    KnowledgeBaseManagementService, create_kb_management,
)
from support_rag.services.resources import (
    KnowledgeBaseNotFoundError, KnowledgeBaseServiceManager, create_kb_manager,
)
from support_rag.services.answer import (
    AnswerService,
    ExternalContextBlocked,
    InvalidLLMResponse,
    KnowledgeBaseAnswerService,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    default_answer_factory,
    default_kb_answer_factory,
)


LOGGER = logging.getLogger(__name__)


def _validation_http_error(error: InvalidLLMResponse) -> HTTPException:
    """Chỉ ghi mã cố định; không ghi prompt, tài liệu hay response của model."""
    LOGGER.warning("Generation validation failed: code=%s", error.code)
    return HTTPException(
        status_code=502, detail=str(error), headers={"X-Generation-Error-Code": error.code},
    )


def create_app(
    loader: Callable[[], OnlineRetrievalService] | None = None,
    answer_factory: Callable[[OnlineRetrievalService], AnswerService | None] = default_answer_factory,
    kb_manager_factory: Callable[[OnlineRetrievalService | None], KnowledgeBaseServiceManager] = create_kb_manager,
    kb_answer_factory: Callable[
        [KnowledgeBaseServiceManager, AnswerService | None], KnowledgeBaseAnswerService | None
    ] = default_kb_answer_factory,
    kb_management_factory: Callable[
        [KnowledgeBaseServiceManager], KnowledgeBaseManagementService
    ] = create_kb_management,
) -> FastAPI:
    """Mặc định chỉ nạp KB; loader tường minh giữ API CSConDa cho tests lịch sử."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        started = time.perf_counter()
        application.state.service = loader() if loader is not None else None
        application.state.answer_service = (
            answer_factory(application.state.service) if application.state.service is not None else None
        )
        application.state.kb_manager = kb_manager_factory(application.state.service)
        if application.state.service is None:
            kb_id = os.environ.get("SUPPORTRAG_KB_ID", "meeting_full")
            try:
                prepared = application.state.kb_manager.prepare(kb_id, "reranker")
            except Exception:
                application.state.kb_manager.close()
                raise
            application.state.default_kb_id = kb_id
            application.state.default_kb_chunks = len(prepared.corpus)
        try:
            # Legacy loader chỉ dùng trong tests cũ; không buộc nó mở PostgreSQL.
            application.state.kb_management = (
                None if loader is not None and kb_management_factory is create_kb_management
                else kb_management_factory(application.state.kb_manager)
            )
        except Exception:
            application.state.kb_manager.close()
            raise
        application.state.kb_answer_service = (
            kb_answer_factory(application.state.kb_manager, application.state.answer_service)
            if application.state.service is None or application.state.answer_service is not None else None
        )
        application.state.startup_seconds = time.perf_counter() - started
        try:
            yield
        finally:
            answer_service = application.state.answer_service
            kb_answer_service = application.state.kb_answer_service
            if kb_answer_service is not None and (
                answer_service is None or kb_answer_service.llm is not answer_service.llm
            ):
                close = getattr(kb_answer_service.llm, "close", None)
                if callable(close):
                    close()
            if answer_service is not None:
                close = getattr(answer_service.llm, "close", None)
                if callable(close):
                    close()
            application.state.answer_service = None
            application.state.kb_answer_service = None
            application.state.service = None
            if application.state.kb_management is not None:
                application.state.kb_management.close()
            application.state.kb_manager.close()
            application.state.kb_manager = None
            application.state.kb_management = None
            application.state.default_kb_id = None
            application.state.default_kb_chunks = None

    application = FastAPI(title="Vietnamese SupportRAG Retrieval API", lifespan=lifespan)

    @application.get("/health")
    def health() -> dict[str, object]:
        service = getattr(application.state, "service", None)
        if service is None:
            kb_id = getattr(application.state, "default_kb_id", None)
            if kb_id is None or getattr(application.state, "kb_manager", None) is None:
                raise HTTPException(status_code=503, detail="Retrieval service is not ready.")
            return {"status": "ready", "kb_id": kb_id,
                    "chunks": application.state.default_kb_chunks,
                    "methods": ["bm25", "dense", "hybrid", "reranker"]}
        return {"status": "ready", "documents": service.document_count, "modes": ["fast", "quality"]}

    def management() -> KnowledgeBaseManagementService:
        service = getattr(application.state, "kb_management", None)
        if service is None:
            raise HTTPException(status_code=503, detail="Knowledge Base management is not ready.")
        return service

    @application.post("/knowledge-bases", response_model=KnowledgeBaseStatusResponse, status_code=201)
    def create_knowledge_base(request: KnowledgeBaseCreateRequest) -> KnowledgeBaseStatusResponse:
        try:
            return KnowledgeBaseStatusResponse(**management().create(request.kb_id))
        except KBConflictError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except (ValueError, OSError, SQLAlchemyError) as error:
            LOGGER.error("KB creation failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Cannot create Knowledge Base.") from error

    @application.get("/knowledge-bases", response_model=list[KnowledgeBaseStatusResponse])
    def list_knowledge_bases() -> list[KnowledgeBaseStatusResponse]:
        try:
            return [KnowledgeBaseStatusResponse(**row) for row in management().list()]
        except (ValueError, OSError, SQLAlchemyError) as error:
            LOGGER.error("KB listing failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Cannot list Knowledge Bases.") from error

    @application.get("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseStatusResponse)
    def get_knowledge_base(
        kb_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9_-]{0,63}$")],
    ) -> KnowledgeBaseStatusResponse:
        try:
            return KnowledgeBaseStatusResponse(**management().get(kb_id))
        except KBMissingError as error:
            raise HTTPException(status_code=404, detail="Knowledge Base not found.") from error
        except (ValueError, OSError, SQLAlchemyError) as error:
            LOGGER.error("KB status failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Knowledge Base status is unavailable.") from error

    @application.post("/knowledge-bases/{kb_id}/documents", response_model=KnowledgeBaseStatusResponse)
    def upload_documents(
        kb_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9_-]{0,63}$")],
        files: Annotated[list[UploadFile], File()],
    ) -> KnowledgeBaseStatusResponse:
        try:
            return KnowledgeBaseStatusResponse(**management().upload(
                kb_id, [(item.filename or "", item.file) for item in files]
            ))
        except KBMissingError as error:
            raise HTTPException(status_code=404, detail="Knowledge Base not found.") from error
        except KBConflictError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except (OSError, SQLAlchemyError) as error:
            LOGGER.error("KB upload failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Knowledge Base upload failed.") from error

    @application.post("/knowledge-bases/{kb_id}/build", response_model=KnowledgeBaseStatusResponse)
    def build_knowledge_base_endpoint(
        kb_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9_-]{0,63}$")],
    ) -> KnowledgeBaseStatusResponse:
        try:
            return KnowledgeBaseStatusResponse(**management().build(kb_id))
        except KBMissingError as error:
            raise HTTPException(status_code=404, detail="Knowledge Base not found.") from error
        except KBConflictError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except FileNotFoundError as error:
            LOGGER.error("KB build missing local resource: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Local model or KB input is missing; check KB status.") from error
        except (ValueError, OSError, RuntimeError, SQLAlchemyError) as error:
            LOGGER.error("KB build failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Knowledge Base build failed; check status.") from error

    @application.post("/search", response_model=SearchResponse)
    def search(request: SearchRequest) -> SearchResponse:
        service = getattr(application.state, "service", None)
        if service is None:
            raise HTTPException(status_code=503, detail="Retrieval service is not ready.")
        try:
            output = service.search(request.query, request.mode, request.top_k)
        except Exception as error:
            LOGGER.error("Retrieval request failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Retrieval is temporarily unavailable.") from error
        return SearchResponse(
            query=output.query,
            mode=output.mode,
            score_type=output.score_type,
            candidate_count=output.candidate_count,
            truncated_pairs=output.truncated_pairs,
            results=[SearchResult(**hit.__dict__) for hit in output.results],
            timings_ms=output.timings_ms,
        )

    @application.post("/knowledge-bases/{kb_id}/search", response_model=KnowledgeBaseSearchResponse)
    def search_knowledge_base(
        kb_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9_-]{0,63}$")],
        request: KnowledgeBaseSearchRequest,
    ) -> KnowledgeBaseSearchResponse:
        manager = getattr(application.state, "kb_manager", None)
        if manager is None:
            raise HTTPException(status_code=503, detail="Knowledge Base retrieval is not ready.")
        try:
            if loader is None or application.state.kb_management is not None:
                management().require_ready(kb_id)
            output = manager.search(kb_id, request.query, request.method, request.top_k)
        except KBNotReadyError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except (KnowledgeBaseNotFoundError, KBMissingError) as error:
            raise HTTPException(status_code=404, detail="Knowledge Base not found.") from error
        except (FileNotFoundError, OSError, ValueError, RuntimeError) as error:
            LOGGER.error("Knowledge Base retrieval unavailable: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Knowledge Base retrieval is unavailable.") from error
        except Exception as error:
            LOGGER.error("Knowledge Base retrieval failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Knowledge Base retrieval is unavailable.") from error
        return KnowledgeBaseSearchResponse(
            kb_id=output.kb_id,
            query=output.query,
            method=output.method,
            results=[KnowledgeBaseSearchResult(**hit.__dict__) for hit in output.results],
            score_type=output.score_type,
            candidate_count=output.candidate_count,
            truncated_pairs=output.truncated_pairs,
            total_time_ms=output.total_time_ms,
        )

    @application.post("/answer", response_model=AnswerResponse)
    def answer(request: AnswerRequest) -> AnswerResponse:
        service = getattr(application.state, "answer_service", None)
        if service is None:
            raise HTTPException(
                status_code=503,
                detail="Groq is not configured. Set GROQ_API_KEY.",
            )
        try:
            output = service.answer(request.query, request.mode, request.top_k)
        except ExternalContextBlocked as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except LLMRateLimited as error:
            raise HTTPException(status_code=429, detail=str(error)) from error
        except LLMTimeout as error:
            raise HTTPException(status_code=504, detail=str(error)) from error
        except LLMUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except InvalidLLMResponse as error:
            raise _validation_http_error(error) from error
        except Exception as error:
            LOGGER.error("Answer request failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Answer generation is temporarily unavailable.") from error
        return AnswerResponse(
            query=output.retrieval.query,
            mode=output.retrieval.mode,
            answer=output.answer,
            sources=list(output.sources),
            retrieved_documents=[SearchResult(**hit.__dict__) for hit in output.retrieval.results],
            model_name=output.model_name,
            input_tokens=output.input_tokens,
            output_tokens=output.output_tokens,
            thought_tokens=output.thought_tokens,
            retrieval_time_ms=output.retrieval_time_ms,
            generation_time_ms=output.generation_time_ms,
            total_time_ms=output.total_time_ms,
            insufficient_information=output.insufficient_information,
            context_truncated=output.context_truncated,
            truncated_document_ids=list(output.truncated_document_ids),
            omitted_document_ids=list(output.omitted_document_ids),
        )

    @application.post("/knowledge-bases/{kb_id}/answer", response_model=KnowledgeBaseAnswerResponse)
    def answer_knowledge_base(
        kb_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9_-]{0,63}$")],
        request: KnowledgeBaseAnswerRequest,
    ) -> KnowledgeBaseAnswerResponse:
        service = getattr(application.state, "kb_answer_service", None)
        if service is None:
            raise HTTPException(status_code=503, detail="Groq is not configured. Set GROQ_API_KEY.")
        try:
            if loader is None or application.state.kb_management is not None:
                management().require_ready(kb_id)
            output = service.answer(kb_id, request.query, request.method, request.top_k)
        except KBNotReadyError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except ExternalContextBlocked as error:
            raise HTTPException(status_code=403, detail=str(error)) from error
        except (KnowledgeBaseNotFoundError, KBMissingError) as error:
            raise HTTPException(status_code=404, detail="Knowledge Base not found.") from error
        except LLMRateLimited as error:
            raise HTTPException(status_code=429, detail=str(error)) from error
        except LLMTimeout as error:
            raise HTTPException(status_code=504, detail=str(error)) from error
        except LLMUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except InvalidLLMResponse as error:
            raise _validation_http_error(error) from error
        except Exception as error:
            LOGGER.error("KB answer request failed: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="Knowledge Base answer is unavailable.") from error
        return KnowledgeBaseAnswerResponse(
            kb_id=output.retrieval.kb_id,
            query=output.retrieval.query,
            method=output.retrieval.method,
            answer=output.answer,
            citations=[KnowledgeBaseCitationResult(**citation.__dict__) for citation in output.citations],
            retrieved_chunks=[KnowledgeBaseSearchResult(**hit.__dict__) for hit in output.retrieval.results],
            prompt_chunk_ids=list(output.prompt_chunk_ids),
            score_type=output.retrieval.score_type,
            candidate_count=output.retrieval.candidate_count,
            truncated_pairs=output.retrieval.truncated_pairs,
            model_name=output.model_name,
            input_tokens=output.input_tokens,
            output_tokens=output.output_tokens,
            thought_tokens=output.thought_tokens,
            retrieval_time_ms=output.retrieval_time_ms,
            generation_time_ms=output.generation_time_ms,
            total_time_ms=output.total_time_ms,
            insufficient_information=output.insufficient_information,
            context_truncated=output.context_truncated,
            truncated_chunk_ids=list(output.truncated_chunk_ids),
            omitted_chunk_ids=list(output.omitted_chunk_ids),
        )

    return application


app = create_app()
