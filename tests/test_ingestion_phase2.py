"""Verify ingestion boundaries using only synthetic input files."""

from __future__ import annotations

import json

import pytest

from support_rag.ingestion import artifacts
from support_rag.services.resources import load_corpus as online_load_corpus


def test_corpus_loader_preserves_order_and_text(tmp_path) -> None:
    path = tmp_path / "corpus.jsonl"
    rows = [
        {"doc_id": "doc-z", "text": "  tiếng Việt  "},
        {"doc_id": "doc-a", "text": "ngữ cảnh\nđầy đủ"},
    ]
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )

    documents = artifacts.load_corpus(path)

    assert [(document.doc_id, document.text) for document in documents] == [
        (row["doc_id"], row["text"]) for row in rows
    ]
    assert online_load_corpus is artifacts.load_corpus


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{\n", "Invalid JSON"),
        ("[]\n", "Expected an object"),
        ('{"doc_id":"a","text":"x","extra":1}\n', "Unexpected corpus fields"),
        ('{"doc_id":"","text":"x"}\n', "non-empty string"),
        ('{"doc_id":"a","text":1}\n', "Corpus text must be a string"),
        (
            '{"doc_id":"a","text":"x"}\n{"doc_id":"a","text":"y"}\n',
            "duplicate doc_id",
        ),
    ],
)
def test_corpus_loader_rejects_invalid_rows(tmp_path, content: str, message: str) -> None:
    path = tmp_path / "corpus.jsonl"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        artifacts.load_corpus(path)


