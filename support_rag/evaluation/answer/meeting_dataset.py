"""Đọc và kiểm tra nhãn đánh giá Meeting Full, không chạy retrieval."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any


EXPECTED_CATEGORIES = {
    "single_fact": 40,
    "paraphrased": 30,
    "multi_hop": 25,
    "temporal": 20,
    "distractor": 15,
    "unanswerable": 20,
}


def load_meeting_cases(path: Path) -> tuple[list[dict[str, Any]], str]:
    """Đọc JSONL và trả SHA-256 của đúng byte fixture."""
    data = path.read_bytes()
    cases = [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]
    if not all(isinstance(case, dict) for case in cases):
        raise ValueError("Mỗi evaluation case phải là JSON object.")
    return cases, hashlib.sha256(data).hexdigest()


def direct_qrels(cases: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Đưa grade 2 về dạng set cho Recall/MRR nhị phân hiện có."""
    return {
        case["query_id"]: {cid for cid, grade in case["relevance"].items() if grade == 2}
        for case in cases if case["answerable"]
    }


def validate_meeting_cases(
    cases: list[dict[str, Any]], chunks: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    documents_dir: Path,
    *, expected_categories: dict[str, int] = EXPECTED_CATEGORIES,
    expected_count: int = 150, expected_answerable: int = 130,
) -> None:
    """Kiểm tra cấu trúc và chứng cứ; mặc định giữ profile lịch sử M8."""
    if Counter(case.get("category") for case in cases) != expected_categories:
        raise ValueError("Số case theo category không khớp protocol.")
    if len(cases) != expected_count or sum(case.get("answerable") is True for case in cases) != expected_answerable:
        raise ValueError(f"Bộ đánh giá cần {expected_count} case, trong đó {expected_answerable} answerable.")

    chunk_by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    if len(chunk_by_id) != len(chunks) or not chunks:
        raise ValueError("Corpus có chunk ID lặp hoặc rỗng.")
    question_keys: set[str] = set()
    query_ids: set[str] = set()
    for case in cases:
        query_id = case.get("query_id")
        question = case.get("question")
        if not isinstance(query_id, str) or not isinstance(question, str) or not question.strip():
            raise ValueError("query_id/question không hợp lệ.")
        key = " ".join(unicodedata.normalize("NFC", question).casefold().split())
        if query_id in query_ids or key in question_keys:
            raise ValueError(f"Query ID hoặc câu hỏi trùng: {query_id}")
        query_ids.add(query_id)
        question_keys.add(key)

        labels = case.get("relevance")
        relevant = case.get("relevant_chunk_ids")
        groups = case.get("evidence_groups")
        quotes = case.get("evidence_quotes")
        if not isinstance(labels, dict) or not isinstance(relevant, list) or not isinstance(groups, list) or not isinstance(quotes, list):
            raise ValueError(f"Nhãn/evidence sai schema: {query_id}")
        if set(labels) != set(relevant) or len(relevant) != len(set(relevant)):
            raise ValueError(f"relevant_chunk_ids không khớp qrels: {query_id}")
        if not set(labels) <= set(chunk_by_id) or any(grade not in (1, 2) for grade in labels.values()):
            raise ValueError(f"Qrels có chunk ID/grade không hợp lệ: {query_id}")

        answerable = case["answerable"]
        if answerable:
            if not case.get("reference_answer") or not case.get("required_facts") or not groups:
                raise ValueError(f"Thiếu đáp án hoặc nhóm bằng chứng: {query_id}")
            if case["reference_answer"] != " ".join(case["required_facts"]):
                raise ValueError(f"Reference answer không khớp các ý bắt buộc: {query_id}")
            if not case.get("accepted_equivalents"):
                raise ValueError(f"Thiếu cách diễn đạt tương đương: {query_id}")
            if len(case["required_facts"]) != len(groups) or len({group.get("fact_id") for group in groups}) != len(groups):
                raise ValueError(f"Số ý bắt buộc không khớp evidence groups: {query_id}")
            if not any(grade == 2 for grade in labels.values()):
                raise ValueError(f"Thiếu bằng chứng trực tiếp: {query_id}")
        elif any((case.get("reference_answer"), case.get("required_facts"), labels, groups, quotes)):
            raise ValueError(f"Unanswerable có nhãn trả lời: {query_id}")
        elif not case.get("unanswerability_rationale"):
            raise ValueError(f"Thiếu lý do từ chối: {query_id}")
        if case["category"] == "multi_hop":
            group_sources = [
                {chunk_by_id[cid]["source_path"] for cid in group.get("alternative_chunk_ids", []) if cid in chunk_by_id}
                for group in groups
            ]
            if len(groups) < 2 or any(len(sources) != 1 for sources in group_sources) or len(set.union(*group_sources)) < 2:
                raise ValueError(f"Multi-hop cần ít nhất hai tài liệu: {query_id}")

        quoted_ids: set[str] = set()
        for item in quotes:
            source_path = item["source_path"]
            source = documents_dir / source_path
            if source.parent != documents_dir or not source.is_file():
                raise ValueError(f"Source path không hợp lệ: {query_id}")
            if item["quote"] not in source.read_text(encoding="utf-8"):
                raise ValueError(f"Quote không có trong transcript: {query_id}")
            for chunk_id in item["chunk_ids"]:
                chunk = chunk_by_id.get(chunk_id)
                if not chunk or chunk["source_path"] != source_path or item["quote"] not in chunk["text"]:
                    raise ValueError(f"Quote không có trong chunk: {query_id}")
                quoted_ids.add(chunk_id)
            # Quét toàn bộ corpus để không bỏ sót chunk chứa cùng bằng chứng nguyên văn.
            actual = {c["chunk_id"] for c in chunks if c["source_path"] == source_path and item["quote"] in c["text"]}
            if actual != set(item["chunk_ids"]):
                raise ValueError(f"Thiếu chunk chứa quote: {query_id}")
        if not quoted_ids <= set(labels):
            raise ValueError(f"Chunk chứa quote thiếu qrel: {query_id}")
        for group in groups:
            alternatives = group.get("alternative_chunk_ids")
            if not isinstance(alternatives, list) or not alternatives or not all(labels.get(cid) == 2 for cid in alternatives):
                raise ValueError(f"Evidence group thiếu chunk trực tiếp: {query_id}")
            direct_quoted_ids = {
                cid for item in quotes if item.get("fact_id") == group.get("fact_id")
                for cid in item["chunk_ids"]
            }
            if not set(alternatives) <= direct_quoted_ids:
                raise ValueError(f"Evidence group chưa có quote: {query_id}")
        expected_sources = {chunk_by_id[cid]["source_path"] for cid, grade in labels.items() if grade == 2}
        if expected_sources != set(case.get("source_paths", [])):
            raise ValueError(f"source_paths không khớp bằng chứng: {query_id}")
