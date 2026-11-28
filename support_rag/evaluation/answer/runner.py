"""Chạy Oracle/Retrieved Context với LLM được tiêm vào và corpus synthetic."""

from __future__ import annotations

import csv
import json
import time
from collections.abc import Mapping, Sequence
from io import StringIO
from pathlib import Path
from typing import Any, Literal

from support_rag.core.io import write_json_atomic, write_jsonl_atomic
from support_rag.core.models import Document, SearchHit, SearchOutput
from support_rag.evaluation.answer.cases import SyntheticCase, build_synthetic_corpus
from support_rag.evaluation.answer.metrics import summarize_results
from support_rag.generation.grounding import (
    INSUFFICIENT_ANSWER, GenerationResult, InvalidLLMResponse,
    build_prompt, parse_llm_answer,
)
from support_rag.retrieval.bm25 import BM25Retriever
from support_rag.retrieval.dense import PASSAGE_PREFIX, DenseRetriever, encode_prefixed_texts
from support_rag.retrieval.preprocessing import unicode_punctuation_tokenize
from support_rag.services.retrieval import OnlineRetrievalService


Setup = Literal["oracle", "retrieved-fast", "retrieved-quality"]


class FakeLLM:
    """Chỉ đọc prompt; phản hồi cố định để thử luồng, không chấm chất lượng."""

    model_name = "fake-answer-eval"

    def generate(self, system: str, user: str) -> str:
        payload = json.loads(user)
        if set(payload) != {"question", "documents"}:
            raise ValueError("Unexpected prompt schema for Fake LLM.")
        documents = payload["documents"]
        if any(not doc["doc_id"].startswith("syn-") for doc in documents):
            raise ValueError("Fake LLM received a non-synthetic document.")
        if not documents:
            result = {"answer": INSUFFICIENT_ANSWER, "sources": [], "insufficient_context": True}
        else:
            result = {
                "answer": "Phản hồi giả lập để kiểm tra pipeline.",
                "sources": [documents[0]["doc_id"]],
                "insufficient_context": False,
            }
        return json.dumps(result, ensure_ascii=False)


def build_synthetic_retriever(
    cases: tuple[SyntheticCase, ...], encoder: Any, reranker: Any = None,
) -> OnlineRetrievalService:
    """Dựng index trong RAM từ đúng 30 documents, không đụng cache CSConDa."""
    documents = build_synthetic_corpus(cases)
    if len(documents) < 10:
        raise ValueError("Synthetic retrieval requires at least 10 documents.")
    bm25 = BM25Retriever(documents, tokenizer=unicode_punctuation_tokenize)
    embeddings = encode_prefixed_texts(
        encoder, [document.text for document in documents], prefix=PASSAGE_PREFIX,
        batch_size=8, show_progress_bar=False,
    )
    dense = DenseRetriever([document.doc_id for document in documents], embeddings)
    return OnlineRetrievalService(documents, bm25, dense, encoder, reranker)


def _oracle_output(question: str, documents: tuple[Document, ...]) -> SearchOutput:
    hits = tuple(
        SearchHit(rank, document.doc_id, document.text, 1.0)
        for rank, document in enumerate(documents, start=1)
    )
    return SearchOutput(question, "fast", hits, "oracle", len(hits), 0, {"total": 0.0})


def _validate_output(output: SearchOutput, question: str, corpus: Mapping[str, str]) -> None:
    ids = [hit.doc_id for hit in output.results]
    if output.query != question or len(ids) != len(set(ids)):
        raise ValueError("Retrieval returned mismatched query or duplicate IDs.")
    for rank, hit in enumerate(output.results, start=1):
        if (
            not hit.doc_id.startswith("syn-") or corpus.get(hit.doc_id) != hit.text
            or hit.rank != rank
        ):
            raise ValueError("Retrieval returned a non-synthetic or invalid document.")


def _citation_error(error: InvalidLLMResponse) -> bool:
    message = str(error)
    return any(term in message for term in (
        "cited", "sources", "cite sources", "document ID",
    ))


def run_case(
    case: SyntheticCase, setup: Setup, llm: FakeLLM,
    corpus: Mapping[str, str], retriever: OnlineRetrievalService | Any = None,
    *, top_k: int = 3,
) -> dict[str, Any]:
    """Generation chỉ nhận question/context; nhãn được đọc sau khi có output."""
    if setup not in ("oracle", "retrieved-fast", "retrieved-quality") or not 1 <= top_k <= 10:
        raise ValueError("Invalid answer evaluation setup or top_k.")
    if not isinstance(llm, FakeLLM):
        raise TypeError("M7.2 only accepts FakeLLM implementations.")
    if setup != "oracle" and retriever is None:
        raise ValueError("Retrieved setup requires a synthetic retriever.")
    question = case.question
    oracle_documents = case.documents
    mode = "quality" if setup == "retrieved-quality" else "fast"
    started = time.perf_counter()
    retrieval_ms = generation_ms = 0.0
    output: SearchOutput | None = None
    prompt = None
    answer: str | None = None
    sources: tuple[str, ...] = ()
    insufficient: bool | None = None
    citation_validity = False
    input_tokens = output_tokens = thought_tokens = None
    error_record: dict[str, str] | None = None
    failure_types: list[str] = []
    stage = "retrieval"
    try:
        retrieval_started = time.perf_counter()
        output = (
            _oracle_output(question, oracle_documents)
            if setup == "oracle" else retriever.search(question, mode, top_k)
        )
        retrieval_ms = (time.perf_counter() - retrieval_started) * 1000
        _validate_output(output, question, corpus)
        stage = "prompt"
        prompt = build_prompt(question, output)
        if any(doc_id not in corpus for doc_id in prompt.included_doc_ids):
            raise ValueError("Prompt contains a document outside the synthetic corpus.")
        stage = "generation"
        if prompt.included_doc_ids:
            generation_started = time.perf_counter()
            try:
                generated = llm.generate(prompt.system, prompt.user)
            finally:
                generation_ms = (time.perf_counter() - generation_started) * 1000
            if isinstance(generated, GenerationResult):
                raw = generated.text
                input_tokens, output_tokens, thought_tokens = (
                    generated.input_tokens, generated.output_tokens, generated.thought_tokens,
                )
            else:
                raw = generated
            stage = "citation"
            answer, sources, insufficient = parse_llm_answer(raw, prompt.included_doc_ids)
        else:
            answer, sources, insufficient = INSUFFICIENT_ANSWER, (), True
        citation_validity = True
    except InvalidLLMResponse as error:
        failure_types.append("citation" if stage == "citation" and _citation_error(error) else "generation")
        error_record = {"stage": stage, "type": type(error).__name__}
    except Exception as error:
        failure_types.append("api" if stage in ("retrieval", "generation") else "prompt_budget")
        error_record = {"stage": stage, "type": type(error).__name__}
        if stage == "retrieval":
            # Không ghi cả ID lạ vào artifact nếu retriever vi phạm corpus synthetic.
            output = None

    retrieved_ids = [hit.doc_id for hit in output.results] if output is not None else []
    prompt_ids = list(prompt.included_doc_ids) if prompt is not None else []
    truncated_ids = list(prompt.truncated_doc_ids) if prompt is not None else []
    required = set(case.supporting_doc_ids)
    retrieved_covered = required.issubset(retrieved_ids) if required else None
    prompt_covered = required.issubset(prompt_ids) and not required.intersection(truncated_ids) if required else None
    if required and not retrieved_covered:
        failure_types.append("retrieval")
    elif required and not prompt_covered:
        # Phần bằng chứng trong document bị cắt là rủi ro, cần người chấm kiểm tra.
        failure_types.append("prompt_budget")
    if answer is not None and (insufficient != (case.expected_behavior == "abstain")):
        failure_types.append("generation")

    return {
        "case_id": case.case_id, "category": case.category, "setup": setup,
        "question": question, "expected_behavior": case.expected_behavior,
        "supporting_doc_ids": list(case.supporting_doc_ids),
        "retrieved_document_ids": retrieved_ids,
        "retrieved_documents": [
            {"doc_id": hit.doc_id, "rank": hit.rank, "score": hit.score}
            for hit in output.results
        ] if output is not None else [],
        "prompt_document_ids": prompt_ids,
        "prompt_documents": json.loads(prompt.user)["documents"] if prompt is not None else [],
        "truncated_document_ids": truncated_ids,
        "omitted_document_ids": list(prompt.omitted_doc_ids) if prompt is not None else [],
        "answer": answer, "sources": list(sources),
        "insufficient_information": insufficient, "completed": answer is not None,
        "citation_validity": citation_validity,
        "retrieved_evidence_covered": retrieved_covered,
        "prompt_evidence_covered": prompt_covered,
        "failure_types": list(dict.fromkeys(failure_types)), "error": error_record,
        "metadata": {
            "model_name": llm.model_name, "llm_kind": "fake",
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "thought_tokens": thought_tokens,
            "score_type": output.score_type if output is not None else None,
            "candidate_count": output.candidate_count if output is not None else None,
        },
        "timings_ms": {"retrieval": retrieval_ms, "generation": generation_ms,
                       "total": (time.perf_counter() - started) * 1000},
    }


def run_evaluation(
    cases: tuple[SyntheticCase, ...], setup: Setup, llm: FakeLLM,
    retriever: OnlineRetrievalService | Any = None, *, top_k: int = 3,
    case_limit: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Giữ toàn bộ corpus khi giới hạn số case để smoke test không đổi ranking."""
    if case_limit is not None and case_limit <= 0:
        raise ValueError("case_limit must be positive.")
    corpus = {doc.doc_id: doc.text for doc in build_synthetic_corpus(cases)}
    selected = cases[:case_limit] if case_limit is not None else cases
    rows = [run_case(case, setup, llm, corpus, retriever, top_k=top_k) for case in selected]
    return rows, summarize_results(rows)


def write_outputs(
    output_dir: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any],
    metadata: Mapping[str, Any], cases: Sequence[SyntheticCase],
) -> None:
    """Ghi nguyên tử các kết quả synthetic; rubric thủ công để trống."""
    output_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl_atomic(output_dir / "results.jsonl", rows)
    write_json_atomic(output_dir / "metrics.json", summary)
    write_json_atomic(output_dir / "metadata.json", metadata)
    by_id = {case.case_id: case for case in cases}
    buffer = StringIO()
    fieldnames = (
        "case_id", "setup", "category", "question", "prompt_documents_json",
        "answer", "sources_json", "expected_behavior", "reference_answer",
        "faithfulness", "correctness", "relevance", "claim_evidence_notes",
    )
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        case = by_id[row["case_id"]]
        writer.writerow({
            "case_id": case.case_id, "setup": row["setup"], "category": case.category,
            "question": case.question,
            "prompt_documents_json": json.dumps(row["prompt_documents"], ensure_ascii=False),
            "answer": row["answer"] or "",
            "sources_json": json.dumps(row["sources"], ensure_ascii=False),
            "expected_behavior": case.expected_behavior,
            "reference_answer": case.reference_answer or "",
            "faithfulness": "", "correctness": "", "relevance": "",
            "claim_evidence_notes": "",
        })
    temporary = output_dir / ".manual_review.csv.tmp"
    temporary.write_text(buffer.getvalue(), encoding="utf-8")
    temporary.replace(output_dir / "manual_review.csv")
