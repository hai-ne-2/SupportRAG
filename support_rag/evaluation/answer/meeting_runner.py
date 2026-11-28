"""Chạy Answer Evaluation trên Meeting Full qua service production, hỗ trợ resume."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from support_rag.core.io import sha256_file, write_json_atomic
from support_rag.evaluation.answer.meeting_metrics import summarize_meeting_answers
from support_rag.generation import grounding
from support_rag.generation.grounding import (
    KB_DOC_ID_PATTERN, KB_SYSTEM_INSTRUCTION, GenerationResult, InvalidLLMResponse,
    LLMRateLimited, LLMTimeout, LLMUnavailable, parse_llm_answer,
)
from support_rag.services.answer import KnowledgeBaseAnswerService
from support_rag.services.retrieval import KnowledgeBaseSearchOutput


METHODS = ("hybrid", "reranker")
TOP_K = 5
FIXTURE_SHA256 = "6e98f2919f09477897059e5801e49f20ca91a261f2f9e487db9275deaa55f2b6"
PROMPT_PROFILE = {"system_sha256": hashlib.sha256(KB_SYSTEM_INSTRUCTION.encode()).hexdigest(),
                  "builder_source_sha256": hashlib.sha256(Path(grounding.__file__).read_bytes()).hexdigest(),
                  "max_prompt_bytes": 8192, "max_doc_bytes": 1400,
                  "template": "grounding.build_prompt JSON question/documents"}


def select_meeting_cases(
    cases: Sequence[Mapping[str, Any]], *, case_ids: Sequence[str] | None = None,
    case_limit: int | None = None,
) -> list[Mapping[str, Any]]:
    """Chọn đúng ID người dùng yêu cầu, giữ thứ tự; không dùng nhãn để lọc."""
    if case_ids is not None and case_limit is not None:
        raise ValueError("Không dùng --case-ids cùng --case-limit.")
    if case_limit is not None and case_limit <= 0:
        raise ValueError("case_limit phải dương.")
    if case_ids is None:
        return list(cases[:case_limit]) if case_limit is not None else list(cases)
    if not case_ids or len(set(case_ids)) != len(case_ids):
        raise ValueError("case_ids rỗng hoặc trùng.")
    by_id = {case["query_id"]: case for case in cases}
    if len(by_id) != len(cases) or any(case_id not in by_id for case_id in case_ids):
        raise ValueError("case_ids không thuộc fixture hoặc fixture có ID trùng.")
    return [by_id[case_id] for case_id in case_ids]


def select_meeting_pairs(
    cases: Sequence[Mapping[str, Any]], methods: Sequence[str],
    selected_pairs: Sequence[tuple[str, str]] | None = None,
) -> list[tuple[str, str]]:
    """Chỉ cho phép cặp thuộc tập case/method đã được chọn; giữ thứ tự gốc."""
    available = [(method, case["query_id"]) for case in cases for method in methods]
    if selected_pairs is None:
        return available
    requested = list(selected_pairs)
    if not requested or len(requested) != len(set(requested)) or not set(requested) <= set(available):
        raise ValueError("Retry pairs rỗng, trùng hoặc nằm ngoài tập đã chọn.")
    requested_set = set(requested)
    return [pair for pair in available if pair in requested_set]


class SearchCapture:
    """Ghi search result trước Generation để phân loại lỗi và kiểm chứng context."""

    def __init__(self, retrieval: Any, kb_id: str = "meeting_full") -> None:
        self.retrieval, self.kb_id = retrieval, kb_id
        self.last: KnowledgeBaseSearchOutput | None = None

    def search(self, kb_id: str, query: str, method: str, top_k: int) -> KnowledgeBaseSearchOutput:
        if kb_id != self.kb_id:
            raise ValueError("KB ID không khớp run.")
        self.last = self.retrieval.search(query, method, top_k)
        return self.last


class PromptCapture:
    """Ghi chính xác documents đã gửi đến LLM, không ghi API key hoặc system prompt."""

    def __init__(self, llm: Any) -> None:
        self.llm = llm
        self.model_name = llm.model_name
        self.documents: list[dict[str, Any]] | None = None
        self.called = False
        self.raw_response: str | None = None

    def generate(self, system: str, user: str) -> Any:
        payload = json.loads(user)
        if set(payload) != {"question", "documents"} or not isinstance(payload["documents"], list):
            raise ValueError("Prompt schema không hợp lệ.")
        self.documents = payload["documents"]
        self.called = True
        response = self.llm.generate(system, user)
        self.raw_response = response.text if isinstance(response, GenerationResult) else response
        return response


def run_meeting_answer_case(
    case: Mapping[str, Any], method: str, service: KnowledgeBaseAnswerService,
    search: SearchCapture, prompt: PromptCapture,
) -> dict[str, Any]:
    """Chỉ đưa question vào service; đọc reference/qrels sau khi đã có output."""
    if method not in METHODS:
        raise ValueError("Retrieval method không hợp lệ.")
    query_id, question = case["query_id"], case["question"]
    search.last = None
    prompt.documents = None
    prompt.called = False
    prompt.raw_response = None
    started = time.perf_counter()
    output = None
    error = None
    status = "completed"
    try:
        output = service.answer("meeting_full", question, method, TOP_K)
    except Exception as exc:
        if isinstance(exc, InvalidLLMResponse):
            status = "citation_error" if any(term in str(exc) for term in
                        ("sources", "document ID", "cite", "cited")) else "generation_error"
        elif isinstance(exc, (LLMTimeout, LLMUnavailable, LLMRateLimited)) or prompt.called:
            status = "generation_error"
        elif search.last is not None:
            status = "context_error"
        else:
            status = "retrieval_error"
        error = {"type": type(exc).__name__, "stage": status}
        # Chỉ lưu mã HTTP an toàn để phân biệt quota với lỗi dịch vụ; không lưu payload.
        cause = exc.__cause__
        http_status = getattr(cause, "code", None)
        if isinstance(exc, (LLMRateLimited, LLMTimeout, LLMUnavailable)) and type(http_status) is int:
            error["http_status"] = http_status
            for label in ("provider_error_type", "provider_error_hint"):
                value = getattr(cause, label, None)
                if value is not None:
                    error[label] = value
            retry_after = getattr(cause, "retry_after_seconds", None)
            if http_status == 429 and isinstance(retry_after, (int, float)):
                error["retry_after_seconds"] = retry_after
    retrieval = output.retrieval if output is not None else search.last
    hits = tuple(retrieval.results) if retrieval is not None else ()
    retrieved_ids = [hit.chunk_id for hit in hits]
    prompt_docs = prompt.documents or []
    prompt_ids = list(output.prompt_chunk_ids) if output is not None else [d["doc_id"] for d in prompt_docs]
    truncated = list(output.truncated_chunk_ids) if output is not None else []
    omitted = list(output.omitted_chunk_ids) if output is not None else []
    if output is None and prompt.called:
        # Lỗi LLM vẫn cần ghi nhận context thực tế để phân tích prompt budget.
        retrieved_text = {hit.chunk_id: hit.text for hit in hits}
        truncated = [doc["doc_id"] for doc in prompt_docs
                     if doc["text"] != retrieved_text.get(doc["doc_id"])]
        omitted = [chunk_id for chunk_id in retrieved_ids if chunk_id not in prompt_ids]
    cited = [citation.chunk_id for citation in output.citations] if output is not None else []
    validity = False
    if output is not None:
        validation_stage = "retrieval_error"
        try:
            if (retrieval.kb_id != "meeting_full" or retrieval.method != method or retrieval.query != question
                    or len(hits) > TOP_K or len(retrieved_ids) != len(set(retrieved_ids))
                    or any(hit.rank != rank or not math.isfinite(hit.score)
                           for rank, hit in enumerate(hits, 1))):
                raise ValueError("Retrieval IDs hoặc scores không nhất quán.")
            validation_stage = "context_error"
            if (len(prompt_ids) != len(set(prompt_ids)) or not set(prompt_ids) <= set(retrieved_ids)
                    or set(truncated) - set(prompt_ids) or set(omitted) & set(prompt_ids)
                    or (prompt_ids and not prompt.called)
                    or (prompt.called and prompt_ids != [doc["doc_id"] for doc in prompt_docs])):
                raise ValueError("Prompt IDs không nhất quán với Retrieval/LLM.")
            validation_stage = "citation_error"
            by_id = {hit.chunk_id: hit for hit in hits}
            if any(c.chunk_id != c.citation_id or c.chunk_id not in by_id
                   or c.document_id != by_id[c.chunk_id].document_id
                   or c.source_path != by_id[c.chunk_id].source_path for c in output.citations):
                raise ValueError("Citation metadata không khớp retrieval.")
            parse_llm_answer(json.dumps({"answer": output.answer, "sources": cited,
                                         "insufficient_context": output.insufficient_information}),
                             tuple(prompt_ids), answer_id_pattern=KB_DOC_ID_PATTERN)
            validity = True
        except (ValueError, InvalidLLMResponse) as exc:
            status = validation_stage
            error = {"type": type(exc).__name__, "stage": status}
    # Qrels/required facts chỉ tham gia phép phân tích hậu nghiệm.
    groups = case["evidence_groups"]
    covered_retrieval = sum(bool(set(retrieved_ids) & set(g["alternative_chunk_ids"])) for g in groups)
    covered_prompt = sum(bool(set(prompt_ids) & set(g["alternative_chunk_ids"])) for g in groups)
    source_metadata = [{"chunk_id": hit.chunk_id, "rank": hit.rank, "score": hit.score,
                        "document_id": hit.document_id,
                        "source_path": hit.source_path, "page_numbers": list(hit.page_numbers),
                        "page_start": hit.page_start, "page_end": hit.page_end}
                       for hit in hits]
    return {
        "query_id": query_id, "category": case["category"], "answerable": case["answerable"],
        "retrieval_method": method, "question": question,
        "reference_answer": case["reference_answer"],
        "required_facts": case["required_facts"],
        "accepted_equivalents": case["accepted_equivalents"],
        "retrieved_chunk_ids": retrieved_ids, "prompt_chunk_ids": prompt_ids,
        "truncated_chunk_ids": truncated, "omitted_chunk_ids": omitted,
        "prompt_documents": prompt_docs, "source_metadata": source_metadata,
        "retrieved_chunks": [
            {"chunk_id": hit.chunk_id, "text": hit.text, "score": hit.score, "rank": hit.rank,
             "document_id": hit.document_id, "source_path": hit.source_path,
             "page_numbers": list(hit.page_numbers), "page_start": hit.page_start,
             "page_end": hit.page_end}
            for hit in hits
        ],
        "retrieval_metadata": {"score_type": retrieval.score_type if retrieval is not None else None,
                               "candidate_count": retrieval.candidate_count if retrieval is not None else None,
                               "truncated_pairs": retrieval.truncated_pairs if retrieval is not None else None},
        "generated_answer": output.answer if output is not None else None,
        "raw_generation": prompt.raw_response,
        "cited_chunk_ids": cited, "citation_id_validity": validity,
        "insufficient_information": output.insufficient_information if output is not None else None,
        "evidence_groups_retrieved": covered_retrieval, "evidence_groups_in_prompt": covered_prompt,
        "evidence_groups_total": len(groups), "prompt_evidence_truncation_risk": bool(set(truncated) &
                         {cid for g in groups for cid in g["alternative_chunk_ids"]}),
        "status": status, "error": error,
        "timings_ms": {"retrieval": output.retrieval_time_ms if output is not None else
                       retrieval.total_time_ms if retrieval is not None else None,
                       "generation": output.generation_time_ms if output is not None else None,
                       "total": output.total_time_ms if output is not None else
                       (time.perf_counter() - started) * 1000},
        "usage": {"input_tokens": output.input_tokens if output is not None else None,
                  "output_tokens": output.output_tokens if output is not None else None,
                  "thought_tokens": output.thought_tokens if output is not None else None},
        "model_name": output.model_name if output is not None else prompt.model_name,
        "semantic_evaluation": {"status": "not_evaluated", "answer_correctness": None,
                                "faithfulness": None, "citation_support": None},
    }


def _write_once(path: Path, value: Mapping[str, Any]) -> None:
    """Link file tạm đã fsync để không ghi đè file ca có sẵn khi resume."""
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def ensure_review_plan(
    path: Path, cases: Sequence[Mapping[str, Any]], methods: Sequence[str],
) -> dict[str, Any]:
    """Chuẩn bị đủ phiếu pilot trước live; không ghi đè phiếu đã tạo."""
    items = [
        {"query_id": case["query_id"], "retrieval_method": method,
         "category": case["category"], "answerable": case["answerable"],
         "question": case["question"], "reference_answer": case["reference_answer"],
         "required_facts": case["required_facts"],
         "accepted_equivalents": case["accepted_equivalents"],
         "generated_answer": None, "prompt_documents": None, "cited_chunk_ids": None,
         "correctness_0_2": None, "faithfulness_supported": None,
         "faithfulness_claims": None, "citation_support_supported": None,
         "citation_support_claims": None, "refusal_behavior": None,
         "semantic_status": "not_evaluated", "rater_id": None, "notes": None}
        for case in cases for method in methods
    ]
    plan = {"fixture_sha256": FIXTURE_SHA256, "planned": len(items), "items": items}
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != plan:
            raise ValueError("Review plan đã có nội dung khác; không ghi đè.")
    else:
        _write_once(path, plan)
    return plan


class MeetingAnswerRunStore:
    """Một manifest cố định và một file bất biến cho mỗi method/query."""

    def __init__(self, directory: Path, manifest: Mapping[str, Any], *, create: bool = True) -> None:
        self.directory = Path(directory)
        self.manifest = dict(manifest)
        path = self.directory / "manifest.json"
        if path.exists():
            if json.loads(path.read_text(encoding="utf-8")) != self.manifest:
                raise ValueError("Run metadata khác manifest đã lưu; dùng output directory mới.")
        elif create:
            _write_once(path, self.manifest)
        elif (self.directory / "rows").exists() or (self.directory / "attempts").exists():
            raise ValueError("Có kết quả hoặc attempt nhưng thiếu manifest.")

    def attempt_path(self, method: str, query_id: str) -> Path:
        """Dùng cùng quy tắc ID an toàn cho mọi đường dẫn của run."""
        if method not in METHODS or not re.fullmatch(r"[a-z0-9_-]+", query_id):
            raise ValueError("Method/query ID không hợp lệ cho đường dẫn output.")
        return self.directory / "attempts" / method / f"{query_id}.json"

    def has_attempt(self, method: str, query_id: str) -> bool:
        path = self.attempt_path(method, query_id)
        if not path.exists():
            return False
        value = json.loads(path.read_text(encoding="utf-8"))
        if value != {"retrieval_method": method, "query_id": query_id}:
            raise ValueError("Saved attempt không khớp method/query ID.")
        return True

    def reserve_attempt(self, method: str, query_id: str) -> None:
        """Ghi trước lời gọi để crash không khiến resume tự gọi API lần nữa."""
        if self.read_case(method, query_id) is not None or self.has_attempt(method, query_id):
            raise FileExistsError("Query-method đã có kết quả hoặc attempt.")
        _write_once(self.attempt_path(method, query_id),
                    {"retrieval_method": method, "query_id": query_id})

    def inspect_pairs(self, cases: Sequence[Mapping[str, Any]], methods: Sequence[str],
                      selected_pairs: Sequence[tuple[str, str]] | None = None) -> dict[str, Any]:
        """Đếm attempts bảo thủ; orphan marker phải được xem xét thủ công."""
        saved = attempted = 0
        orphans: list[str] = []
        pairs = select_meeting_pairs(cases, methods, selected_pairs)
        for method, query_id in pairs:
            row = self.read_case(method, query_id)
            marker = self.has_attempt(method, query_id)
            saved += row is not None
            attempted += marker or row is not None
            if marker and row is None:
                orphans.append(f"{method}/{query_id}")
        return {"planned": len(pairs), "saved": saved,
                "attempted": attempted, "remaining_unattempted": len(pairs) - attempted,
                "orphan_attempts": orphans}

    def read_case(self, method: str, query_id: str) -> dict[str, Any] | None:
        if method not in METHODS or not re.fullmatch(r"[a-z0-9_-]+", query_id):
            raise ValueError("Method/query ID không hợp lệ cho đường dẫn output.")
        path = self.directory / "rows" / method / f"{query_id}.json"
        if not path.exists():
            return None
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("retrieval_method") != method or row.get("query_id") != query_id:
            raise ValueError("Saved result không khớp method/query ID.")
        return row

    def ensure_review_template(self, row: Mapping[str, Any], case: Mapping[str, Any]) -> None:
        """Phục hồi template thiếu sau crash, không sửa bản đã được người chấm điền."""
        method, query_id = row["retrieval_method"], row["query_id"]
        path = self.directory / "review_templates" / method / f"{query_id}.json"
        if path.exists():
            return
        template = {"query_id": query_id, "retrieval_method": method,
                    "category": case["category"], "question": case["question"],
                    "answerable": case["answerable"],
                    "reference_answer": case["reference_answer"],
                    "required_facts": case["required_facts"],
                    "accepted_equivalents": case["accepted_equivalents"],
                    "prompt_documents": row["prompt_documents"],
                    "generated_answer": row["generated_answer"],
                    "cited_chunk_ids": row["cited_chunk_ids"],
                    "rater_id": None, "correctness_0_2": None,
                    "faithfulness_supported": None, "faithfulness_claims": None,
                    "citation_support_supported": None, "citation_support_claims": None,
                    "refusal_behavior": None, "semantic_status": "not_evaluated",
                    "notes": None}
        _write_once(path, template)

    def save_case(self, row: Mapping[str, Any], case: Mapping[str, Any]) -> None:
        method, query_id = row["retrieval_method"], row["query_id"]
        if self.read_case(method, query_id) is not None:
            raise FileExistsError("Không ghi đè kết quả query đã lưu.")
        _write_once(self.directory / "rows" / method / f"{query_id}.json", row)
        self.ensure_review_template(row, case)


def build_unavailable_retry_metadata(
    parent_dir: Path, parent_manifest: Mapping[str, Any],
    cases: Sequence[Mapping[str, Any]], methods: Sequence[str],
    expected_pairs: Sequence[tuple[str, str]],
) -> dict[str, Any]:
    """Chỉ cho retry các lỗi service đã lưu; khóa run mới vào toàn bộ run gốc."""
    manifest_path = parent_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Run gốc thiếu manifest.")
    parent = MeetingAnswerRunStore(parent_dir, parent_manifest, create=False)
    pairs = select_meeting_pairs(cases, methods)
    requested = set(select_meeting_pairs(cases, methods, expected_pairs))
    progress = parent.inspect_pairs(cases, methods)
    if progress["saved"] != len(pairs) or progress["attempted"] != len(pairs) or progress["orphan_attempts"]:
        raise ValueError("Run gốc chưa có đủ results/attempts; không retry.")
    unavailable: set[tuple[str, str]] = set()
    row_hashes: dict[str, str] = {}
    for method, query_id in pairs:
        row = parent.read_case(method, query_id)
        if row is None:
            raise ValueError("Run gốc thiếu result.")
        row_hashes[f"{method}/{query_id}"] = sha256_file(parent_dir / "rows" / method / f"{query_id}.json")
        if row["status"] == "generation_error" and row.get("error") == {
            "stage": "generation_error", "type": "LLMUnavailable",
        }:
            unavailable.add((method, query_id))
    if unavailable != requested:
        raise ValueError("Các cặp LLMUnavailable không khớp danh sách retry đã duyệt.")
    return {"reason": "LLMUnavailable", "pairs": [list(pair) for pair in pairs if pair in requested],
            "parent_manifest_sha256": sha256_file(manifest_path), "parent_row_sha256": row_hashes}


def run_meeting_answers(
    cases: Sequence[Mapping[str, Any]], methods: Sequence[str], service: KnowledgeBaseAnswerService,
    search: SearchCapture, prompt: PromptCapture, store: MeetingAnswerRunStore,
    *, case_limit: int | None = None, case_ids: Sequence[str] | None = None,
    max_new_requests: int | None = None,
    selected_pairs: Sequence[tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Resume theo từng query; lỗi đã ghi không tự gọi lại Gemini."""
    if not methods or len(set(methods)) != len(methods) or not set(methods) <= set(METHODS):
        raise ValueError("Methods không hợp lệ.")
    if ((case_limit is not None and case_limit <= 0)
            or (max_new_requests is not None and max_new_requests <= 0)):
        raise ValueError("Giới hạn case/request phải dương.")
    selected = select_meeting_cases(cases, case_ids=case_ids, case_limit=case_limit)
    pairs = select_meeting_pairs(selected, methods, selected_pairs)
    planned_by_method = {method: sum(pair[0] == method for pair in pairs) for method in METHODS}
    new_count = 0
    rows = []
    for case in selected:
        for method in methods:
            if (method, case["query_id"]) not in pairs:
                continue
            existing = store.read_case(method, case["query_id"])
            if existing is not None:
                store.ensure_review_template(existing, case)
                rows.append(existing)
                continue
            if store.has_attempt(method, case["query_id"]):
                raise RuntimeError(f"Attempt chưa có kết quả: {method}/{case['query_id']}; không tự gọi lại API.")
            if max_new_requests is not None and new_count >= max_new_requests:
                continue
            store.reserve_attempt(method, case["query_id"])
            row = run_meeting_answer_case(case, method, service, search, prompt)
            store.save_case(row, case)
            rows.append(row)
            new_count += 1
    summary = summarize_meeting_answers(rows, planned_per_method=planned_by_method if selected_pairs is not None
                                        else len(selected))
    summary["run_progress"] = {"selected_cases_per_method": len(selected) if selected_pairs is None
                               else planned_by_method,
                               "planned": len(pairs), "saved": len(rows),
                               "new_requests": new_count}
    write_json_atomic(store.directory / "summary.json", summary)
    return rows, summary
