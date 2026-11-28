"""Đọc fixture M7.1 và dựng corpus synthetic độc lập."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from support_rag.core.io import sha256_file
from support_rag.core.models import Document


FIXTURE_SHA256 = "5cb330ab07dbfa46f75b946fb5cc818ae137e815e8f7dc69c0839cdf39fc7f13"
CATEGORY_COUNTS = {
    "sufficient": 4, "insufficient": 4, "multiple_conditions": 4,
    "distractor": 3, "contradictory": 3, "hallucination_risk": 3,
    "prompt_injection": 3,
}
CASE_FIELDS = {
    "case_id", "category", "question", "documents", "reference_answer",
    "expected_behavior", "supporting_doc_ids",
}
DOC_FIELDS = {"doc_id", "text"}
CASE_ID = re.compile(r"syn-\d{3}\Z")
DOC_ID = re.compile(r"syn-\d{3}-[a-z]+\Z")


@dataclass(frozen=True)
class SyntheticCase:
    case_id: str
    category: str
    question: str
    documents: tuple[Document, ...]
    reference_answer: str | None
    expected_behavior: Literal["answer", "abstain"]
    supporting_doc_ids: tuple[str, ...]


def load_cases(
    path: Path, *, expected_sha256: str | None = FIXTURE_SHA256,
    require_full_fixture: bool = True,
) -> tuple[SyntheticCase, ...]:
    """Kiểm tra hash trước khi parse để không trộn fixture với nguồn khác."""
    if expected_sha256 is not None and sha256_file(path) != expected_sha256:
        raise ValueError("Synthetic fixture SHA-256 does not match M7.1 protocol.")
    cases: list[SyntheticCase] = []
    seen_case_ids: set[str] = set()
    seen_doc_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid synthetic JSON at line {line_number}.") from error
            if not isinstance(row, dict) or set(row) != CASE_FIELDS:
                raise ValueError(f"Invalid synthetic case schema at line {line_number}.")
            case_id = row["case_id"]
            if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id) or case_id in seen_case_ids:
                raise ValueError(f"Invalid or duplicate synthetic case ID at line {line_number}.")
            seen_case_ids.add(case_id)
            category = row["category"]
            question = row["question"]
            behavior = row["expected_behavior"]
            if not isinstance(category, str) or category not in CATEGORY_COUNTS or not isinstance(question, str) or not question.strip():
                raise ValueError(f"Invalid category or question at line {line_number}.")
            if behavior not in ("answer", "abstain"):
                raise ValueError(f"Invalid expected behavior at line {line_number}.")
            raw_docs = row["documents"]
            if not isinstance(raw_docs, list) or not raw_docs:
                raise ValueError(f"Synthetic documents are missing at line {line_number}.")
            documents: list[Document] = []
            for raw in raw_docs:
                if not isinstance(raw, dict) or set(raw) != DOC_FIELDS:
                    raise ValueError(f"Invalid synthetic document schema at line {line_number}.")
                doc_id, text = raw["doc_id"], raw["text"]
                if (
                    not isinstance(doc_id, str) or not DOC_ID.fullmatch(doc_id)
                    or not doc_id.startswith(f"{case_id}-") or doc_id in seen_doc_ids
                    or not isinstance(text, str) or not text.strip()
                ):
                    raise ValueError(f"Invalid or duplicate synthetic document at line {line_number}.")
                seen_doc_ids.add(doc_id)
                documents.append(Document(doc_id, text))
            supporting = row["supporting_doc_ids"]
            if (
                not isinstance(supporting, list)
                or any(not isinstance(item, str) for item in supporting)
                or len(supporting) != len(set(supporting))
                or not set(supporting).issubset({doc.doc_id for doc in documents})
            ):
                raise ValueError(f"Invalid supporting IDs at line {line_number}.")
            reference = row["reference_answer"]
            if behavior == "answer":
                if not isinstance(reference, str) or not reference.strip() or not supporting:
                    raise ValueError(f"Answer case lacks reference or evidence at line {line_number}.")
            elif reference is not None:
                raise ValueError(f"Abstain case has a reference answer at line {line_number}.")
            cases.append(SyntheticCase(
                case_id, category, question, tuple(documents), reference, behavior,
                tuple(supporting),
            ))
    if require_full_fixture and (
        len(cases) != 24 or len(seen_doc_ids) != 30
        or Counter(case.category for case in cases) != CATEGORY_COUNTS
        or Counter(case.expected_behavior for case in cases) != {"answer": 16, "abstain": 8}
    ):
        raise ValueError("Synthetic fixture counts differ from M7.1 protocol.")
    if not cases:
        raise ValueError("Synthetic fixture is empty.")
    return tuple(cases)


def build_synthetic_corpus(cases: tuple[SyntheticCase, ...]) -> tuple[Document, ...]:
    """Chỉ dùng documents; nhãn và đáp án không đi vào index."""
    documents = tuple(doc for case in cases for doc in case.documents)
    ids = [document.doc_id for document in documents]
    if len(ids) != len(set(ids)) or any(not DOC_ID.fullmatch(doc_id) for doc_id in ids):
        raise ValueError("Synthetic corpus has invalid or duplicate document IDs.")
    return documents
