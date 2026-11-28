"""Xuất/nhập phiếu chấm thủ công Meeting Full và tổng hợp nhãn đã duyệt."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from support_rag.evaluation.answer.full_run import BATCH_SIZE, FullMeetingRunStore, select_full_batch
from support_rag.evaluation.answer.meeting_runner import METHODS, _write_once


def _write_bytes_once(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as handle:
        pending = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
    try:
        os.link(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def _review_result(row: Mapping[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {"status": "pending", "answer": None, "retrieved_chunks": [],
                "prompt_documents": [], "cited_chunk_ids": [], "cited_evidence": [],
                "timings_ms": None, "error": None}
    cited = set(row["cited_chunk_ids"])
    return {"status": row["status"], "answer": row["generated_answer"],
            "retrieved_chunks": row["retrieved_chunks"],
            "prompt_documents": row["prompt_documents"],
            "cited_chunk_ids": row["cited_chunk_ids"],
            "cited_evidence": [doc for doc in row["prompt_documents"] if doc["doc_id"] in cited],
            "truncated_chunk_ids": row["truncated_chunk_ids"],
            "omitted_chunk_ids": row["omitted_chunk_ids"],
            "citation_id_validity": row["citation_id_validity"],
            "insufficient_information": row["insufficient_information"],
            "timings_ms": row["timings_ms"], "error": row["error"],
            "execution": row["execution"], "model_name": row["model_name"]}


def _blank_scores() -> dict[str, Any]:
    return {"review_status": "not_evaluated", "answer_correctness": None,
            "faithfulness_supported": None, "faithfulness_claims": None,
            "citation_support_supported": None, "citation_support_claims": None,
            "refusal_behavior": "not_evaluated", "error_category": "not_evaluated",
            "reviewer_id": None, "reviewer_notes": None}


def _select_review_cases(cases: Sequence[Mapping[str, Any]], batch_id: int,
                         cohort_query_ids: Sequence[str] | None) -> list[Mapping[str, Any]]:
    if cohort_query_ids is None:
        return select_full_batch(cases, batch_id)
    if (len(cohort_query_ids) != 145 or len(set(cohort_query_ids)) != 145
            or type(batch_id) is not int or not 1 <= batch_id <= 15):
        raise ValueError("Cohort review cần 145 query IDs duy nhất và batch ID 1..15.")
    by_id = {case["query_id"]: case for case in cases}
    if len(by_id) != len(cases) or any(query_id not in by_id for query_id in cohort_query_ids):
        raise ValueError("Cohort review có query ID thiếu hoặc trùng trong fixture.")
    selected_ids = cohort_query_ids[(batch_id - 1) * BATCH_SIZE:batch_id * BATCH_SIZE]
    return [by_id[query_id] for query_id in selected_ids]


def review_batch_payload(cases: Sequence[Mapping[str, Any]], batch_id: int,
                         store: FullMeetingRunStore, *,
                         cohort_query_ids: Sequence[str] | None = None) -> dict[str, Any]:
    entries = []
    for case in _select_review_cases(cases, batch_id, cohort_query_ids):
        ground_truth = {key: case[key] for key in (
            "query_id", "category", "question", "answerable", "reference_answer",
            "required_facts", "accepted_equivalents", "evidence_quotes", "source_paths",
            "evidence_groups", "relevant_chunk_ids", "unanswerability_rationale",
        )}
        methods = {}
        for method in METHODS:
            history = store.history(method, case["query_id"])
            methods[method] = {"result": _review_result(history[-1][1] if history else None),
                               "scores": _blank_scores()}
        entries.append({"ground_truth": ground_truth, "methods": methods})
    return {"run_id": store.manifest["run_id"], "fixture_sha256": store.manifest["fixture_sha256"],
            "manifest": store.manifest,
            "batch_id": batch_id, "cases": entries}


def export_review_batch(cases: Sequence[Mapping[str, Any]], batch_id: int,
                        store: FullMeetingRunStore, *,
                        cohort_query_ids: Sequence[str] | None = None,
                        cohort_id: str | None = None) -> tuple[Path, Path]:
    """Tên export gắn hash nội dung; re-export sau retry không ghi đè bản cũ."""
    if (cohort_query_ids is None) != (cohort_id is None):
        raise ValueError("Cohort ID và danh sách query IDs phải đi cùng nhau.")
    payload = review_batch_payload(cases, batch_id, store,
                                   cohort_query_ids=cohort_query_ids)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    version = hashlib.sha256(raw).hexdigest()[:12]
    parent = store.directory / "review_exports"
    if cohort_id is not None:
        parent /= f"cohort_{cohort_id}"
    root = parent / f"batch_{batch_id:02d}_{version}"
    json_path = root / "scores.json"
    if not json_path.exists():
        _write_bytes_once(json_path, raw + b"\n")
    index = ["# Batch %02d — Manual Answer Evaluation" % batch_id, "",
             f"Run: `{store.manifest['run_id']}`; fixture: `{store.manifest['fixture_sha256']}`.", "",
             "Chỉ nhập điểm trong `scores.json`; các điểm đang là `not_evaluated`.", ""]
    rendered_cases = []
    for entry in payload["cases"]:
        gt = entry["ground_truth"]
        qid = gt["query_id"]
        index.append(f"- [{qid}]({qid}.md) — {gt['category']}")
        lines = [f"# {qid} — {gt['category']}", "", f"**Question:** {gt['question']}", "",
                 f"**Answerable:** {gt['answerable']}", "",
                 f"**Reference Answer:** {gt['reference_answer']}", "",
                 f"**Unanswerability Rationale:** {gt['unanswerability_rationale']}", "",
                 "**Required Facts:**", *(f"- {fact}" for fact in gt["required_facts"]), "",
                 "**Accepted Equivalents:**",
                 *(f"- {item}" for item in gt["accepted_equivalents"]), "",
                 "**Evidence Quotes:**"]
        for quote in gt["evidence_quotes"]:
            lines.extend([f"- {quote['source_path']} ({', '.join(quote['chunk_ids'])}): {quote['quote']}"])
        lines.extend(["", "**Source Paths:** " + ", ".join(gt["source_paths"]), ""])
        lines.extend(["**Evidence Groups:**", "",
                      json.dumps(gt["evidence_groups"], ensure_ascii=False, indent=2), ""])
        for method in METHODS:
            result = entry["methods"][method]["result"]
            lines.extend([f"## {method}", "", f"**Status:** {result['status']}", "",
                          f"**Answer:** {result['answer']}", "",
                          "**Citations:** " + ", ".join(result["cited_chunk_ids"]), "",
                          f"**Error:** {result['error']}", "",
                          f"**Timings:** {result['timings_ms']}", "",
                          "**Retrieved Chunks:**"])
            for hit in result["retrieved_chunks"]:
                lines.extend([f"### Rank {hit['rank']} — {hit['chunk_id']}",
                              f"Source: {hit['source_path']}; score: {hit['score']}", "",
                              hit["text"], ""])
            lines.append("**Actual Prompt Context:**")
            for doc in result["prompt_documents"]:
                lines.extend([f"### {doc['doc_id']} — {doc['source_path']}", "",
                              doc["text"], ""])
            lines.append("**Cited Evidence:**")
            for doc in result["cited_evidence"]:
                lines.extend([f"### {doc['doc_id']} — {doc['source_path']}", "",
                              doc["text"], ""])
            lines.extend([f"Truncated: {result.get('truncated_chunk_ids', [])}; "
                          f"Omitted: {result.get('omitted_chunk_ids', [])}", ""])
        lines.extend(["## Manual Scores", "",
                      "| Metric | Hybrid | Reranker |", "| --- | --- | --- |",
                      "| Answer Correctness | not_evaluated | not_evaluated |",
                      "| Faithfulness | not_evaluated | not_evaluated |",
                      "| Citation Support | not_evaluated | not_evaluated |",
                      "| Refusal Behavior | not_evaluated | not_evaluated |", "",
                      "Reviewer Notes: not_evaluated", ""])
        rendered = "\n".join(lines) + "\n"
        rendered_cases.append(rendered.rstrip("\n"))
        path = root / f"{qid}.md"
        if not path.exists():
            _write_bytes_once(path, rendered.encode("utf-8"))
    index_path = root / "index.md"
    if not index_path.exists():
        _write_bytes_once(index_path, ("\n".join(index) + "\n").encode("utf-8"))
    if cohort_id is not None:
        combined = root / f"batch_{batch_id:02d}_combined.md"
        header = (f"# M8.5 — Batch {batch_id:02d}: {len(payload['cases'])} câu hỏi, "
                  f"{2 * len(payload['cases'])} responses\n\n"
                  f"- Run: `{store.manifest['run_id']}`; cohort: `{cohort_id}`.\n"
                  "- Nội dung cuộc họp hoàn toàn synthetic.\n"
                  "- Actual Prompt Context là văn bản thực sự gửi vào model, kể cả chunk bị truncate.\n"
                  "- Chưa chấm điểm: `scores.json` giữ `not_evaluated`.\n"
                  f"- SHA-256 scores.json: `{hashlib.sha256(json_path.read_bytes()).hexdigest()}`.\n\n")
        content = (header + "---\n\n" + "\n\n---\n\n".join(rendered_cases) + "\n").encode("utf-8")
        if combined.exists():
            if combined.read_bytes() != content:
                raise FileExistsError(f"Batch đã xuất với nội dung khác: {combined}")
        else:
            _write_bytes_once(combined, content)
    return index_path, json_path


def _validate_scores(scores: Mapping[str, Any], row: Mapping[str, Any]) -> None:
    if set(scores) != set(_blank_scores()):
        raise ValueError("Schema điểm thủ công không hợp lệ.")
    if scores.get("review_status") != "approved" or not isinstance(scores.get("reviewer_id"), str) or not scores["reviewer_id"].strip():
        raise ValueError("Điểm cần review_status=approved và reviewer_id.")
    if scores.get("reviewer_notes") is not None and not isinstance(scores["reviewer_notes"], str):
        raise ValueError("Reviewer notes phải là chuỗi hoặc null.")
    if scores.get("error_category") not in (
        "not_evaluated", "none", "api_error", "citation_validation_error",
        "retrieval_error", "context_error", "generation_error",
    ):
        raise ValueError("Error category không hợp lệ.")
    if row["status"] != "completed":
        if (scores.get("answer_correctness") is not None or
                any(scores.get(key) is not None for key in (
                    "faithfulness_supported", "faithfulness_claims",
                    "citation_support_supported", "citation_support_claims",
                ))):
            raise ValueError("API/citation error không có answer để chấm ngữ nghĩa.")
        if scores["error_category"] in ("not_evaluated", "none"):
            raise ValueError("Response lỗi cần error_category rõ ràng.")
        allowed_error = {
            "citation_error": {"citation_validation_error"},
            "retrieval_error": {"retrieval_error"},
            "context_error": {"context_error"},
            "generation_error": {"api_error", "generation_error"},
        }.get(row["status"], set())
        if scores["error_category"] not in allowed_error:
            raise ValueError("Error category không khớp execution status.")
        if scores["refusal_behavior"] != "not_evaluated":
            raise ValueError("Response lỗi không có hành vi từ chối để chấm.")
        return
    if scores["error_category"] != "none":
        raise ValueError("Response completed không có execution error.")
    if row["answerable"]:
        if type(scores.get("answer_correctness")) is not int or scores["answer_correctness"] not in (0, 1, 2):
            raise ValueError("Answer Correctness phải là 0/1/2.")
    elif scores.get("answer_correctness") is not None:
        raise ValueError("Unanswerable không dùng Answer Correctness.")
    expected_refusal = ("wrong_refusal" if row["answerable"] else "correct_refusal") if row[
        "insufficient_information"] else ("not_applicable" if row["answerable"] else "failed_to_refuse")
    if scores.get("refusal_behavior") != expected_refusal:
        raise ValueError("Refusal behavior không khớp nhãn answerable và response.")
    if row["answerable"] and row["insufficient_information"] and scores["answer_correctness"] != 0:
        raise ValueError("Từ chối sai cần Answer Correctness bằng 0.")
    if row["insufficient_information"] and any(scores.get(key) is not None for key in (
        "faithfulness_supported", "faithfulness_claims", "citation_support_supported",
        "citation_support_claims",
    )):
        raise ValueError("Response từ chối không có claim để chấm Faithfulness/Citation Support.")
    if row["insufficient_information"]:
        return
    for prefix in ("faithfulness", "citation_support"):
        numerator, denominator = (scores.get(prefix + suffix) for suffix in ("_supported", "_claims"))
        if (type(numerator) is not int or type(denominator) is not int
                or not 0 <= numerator <= denominator or denominator == 0):
            raise ValueError(f"{prefix} cần số claim và số claim được hỗ trợ hợp lệ.")


def import_review_batch(path: Path, cases: Sequence[Mapping[str, Any]],
                        store: FullMeetingRunStore, *,
                        cohort_query_ids: Sequence[str] | None = None) -> int:
    """So sánh toàn bộ ground truth/output trước khi nhận điểm; nhãn duyệt bất biến."""
    submitted = json.loads(path.read_text(encoding="utf-8"))
    expected = review_batch_payload(cases, submitted["batch_id"], store,
                                    cohort_query_ids=cohort_query_ids)
    if (submitted.keys() != expected.keys() or len(submitted["cases"]) != len(expected["cases"])
            or any(set(entry) != {"ground_truth", "methods"}
                   or set(entry["methods"]) != set(METHODS)
                   or any(set(entry["methods"][method]) != {"result", "scores"}
                          for method in METHODS) for entry in submitted["cases"])
            or any(entry["ground_truth"] != original["ground_truth"] or
                   {method: entry["methods"][method]["result"] for method in METHODS} !=
                   {method: original["methods"][method]["result"] for method in METHODS}
                   for entry, original in zip(submitted["cases"], expected["cases"]))
            or submitted["run_id"] != expected["run_id"]
            or submitted["fixture_sha256"] != expected["fixture_sha256"]
            or submitted["manifest"] != expected["manifest"]):
        raise ValueError("Phiếu chấm khác fixture/run hiện tại; xuất lại sau retry.")
    approved = []
    for entry in submitted["cases"]:
        query_id = entry["ground_truth"]["query_id"]
        for method in METHODS:
            scores = entry["methods"][method]["scores"]
            if not isinstance(scores, dict) or set(scores) != set(_blank_scores()):
                raise ValueError("Schema điểm thủ công không hợp lệ.")
            if scores["review_status"] == "not_evaluated":
                if scores != _blank_scores():
                    raise ValueError("Phiếu chưa chấm phải giữ nguyên các trường not_evaluated.")
                continue
            row_history = store.history(method, query_id)
            if not row_history:
                raise ValueError("Không thể chấm cặp chưa chạy.")
            _validate_scores(scores, row_history[-1][1])
            attempt = row_history[-1][0]["attempt"]
            target = store.directory / "judgments" / method / query_id / f"{attempt:02d}.json"
            value = {"query_id": query_id, "method": method,
                     "run_id": store.manifest["run_id"],
                     "attempt": row_history[-1][0]["attempt"], "scores": scores}
            if target.exists():
                if json.loads(target.read_text(encoding="utf-8")) != value:
                    raise FileExistsError(f"Điểm đã duyệt, không ghi đè: {method}/{query_id}.")
                continue
            approved.append((target, value))
    for target, value in approved:
        _write_once(target, value)
    return len(approved)


def summarize_manual_full(cases: Sequence[Mapping[str, Any]],
                          store: FullMeetingRunStore) -> dict[str, Any]:
    """Báo mẫu số rõ ràng; chỉ dùng nhãn đã duyệt, không tự đoán semantic score."""
    output: dict[str, Any] = {}
    for method in METHODS:
        categories: dict[str, Any] = {}
        for category in ("overall", *sorted({case["category"] for case in cases})):
            subset = [case for case in cases if category == "overall" or case["category"] == category]
            judged = correctness_sum = faith_num = faith_den = cite_num = cite_den = errors = 0
            refusal_counts = {"correct_refusal": 0, "wrong_refusal": 0,
                              "failed_to_refuse": 0, "not_applicable": 0,
                              "not_evaluated": 0}
            for case in subset:
                history = store.history(method, case["query_id"])
                row = history[-1][1] if history else None
                if row is not None and row["status"] != "completed":
                    errors += 1
                attempt = history[-1][0]["attempt"] if history else 0
                target = store.directory / "judgments" / method / case["query_id"] / f"{attempt:02d}.json"
                if not target.exists():
                    continue
                judgment = json.loads(target.read_text(encoding="utf-8"))
                if (row is None or judgment.get("attempt") != history[-1][0]["attempt"]
                        or judgment.get("query_id") != case["query_id"]
                        or judgment.get("method") != method
                        or judgment.get("run_id") != store.manifest["run_id"]):
                    raise ValueError("Nhãn đã duyệt không khớp attempt hiện tại.")
                scores = judgment["scores"]
                judged += 1
                refusal_counts[scores["refusal_behavior"]] += 1
                if case["answerable"] and row["status"] == "completed":
                    correctness_sum += scores["answer_correctness"]
                if row["status"] == "completed" and not row["insufficient_information"]:
                    faith_num += scores["faithfulness_supported"]
                    faith_den += scores["faithfulness_claims"]
                    cite_num += scores["citation_support_supported"]
                    cite_den += scores["citation_support_claims"]
            answerable = sum(case["answerable"] for case in subset)
            categories[category] = {
                "planned": len(subset), "answerable": answerable, "approved": judged,
                "not_evaluated": len(subset) - judged, "execution_errors": errors,
                "answer_correctness": None if judged < len(subset) else correctness_sum / (2 * answerable) if answerable else None,
                "faithfulness": faith_num / faith_den if faith_den else None,
                "faithfulness_claims_judged": faith_den,
                "citation_support": cite_num / cite_den if cite_den else None,
                "citation_claims_judged": cite_den,
                "manual_refusal_behavior": refusal_counts,
            }
        output[method] = categories
    return output
