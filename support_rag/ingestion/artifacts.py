"""Read validated corpus artifacts without changing source text or row order."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from support_rag.core.models import Document


def read_jsonl_objects(path: Path) -> Iterable[dict[str, Any]]:
    """Read JSONL objects, retaining the existing validation errors."""
    with path.open("r", encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON in {path}:{line_number}: {error}") from error
            if not isinstance(value, dict):
                raise ValueError(f"Expected an object in {path}:{line_number}.")
            yield value


def load_corpus(path: Path) -> tuple[Document, ...]:
    """Load corpus JSONL without changing document text."""
    documents: list[Document] = []
    for record in read_jsonl_objects(path):
        if set(record) != {"doc_id", "text"}:
            raise ValueError(f"Unexpected corpus fields: {sorted(record)}")
        if not isinstance(record["doc_id"], str) or not record["doc_id"]:
            raise ValueError("Corpus doc_id must be a non-empty string.")
        if not isinstance(record["text"], str):
            raise ValueError("Corpus text must be a string.")
        documents.append(Document(doc_id=record["doc_id"], text=record["text"]))
    if len({document.doc_id for document in documents}) != len(documents):
        raise ValueError("Corpus contains duplicate doc_id values.")
    return tuple(documents)
