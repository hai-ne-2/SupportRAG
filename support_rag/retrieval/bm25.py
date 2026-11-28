"""Deterministic BM25 retrieval using lowercase whitespace tokenization."""

from __future__ import annotations

from collections.abc import Callable
from typing import Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from support_rag.core.models import Document, RetrievalHit


def lowercase_whitespace_tokenize(text: str) -> list[str]:
    """Lowercase text and split on whitespace while preserving diacritics."""
    if not isinstance(text, str):
        raise TypeError(f"Expected text to be str, received {type(text).__name__}.")
    return text.lower().split()


class BM25Retriever:
    """BM25Okapi wrapper with stable document-ID tie-breaking."""

    def __init__(
        self,
        documents: Sequence[Document],
        *,
        k1: float = 1.5,
        b: float = 0.75,
        epsilon: float = 0.25,
        tokenizer: Callable[[str], list[str]] = lowercase_whitespace_tokenize,
    ) -> None:
        if not documents:
            raise ValueError("Corpus must contain at least one document.")
        if k1 < 0:
            raise ValueError("k1 must be non-negative.")
        if not 0 <= b <= 1:
            raise ValueError("b must be between 0 and 1.")
        if epsilon < 0:
            raise ValueError("epsilon must be non-negative.")

        doc_ids = [document.doc_id for document in documents]
        if any(not doc_id for doc_id in doc_ids):
            raise ValueError("Document IDs must be non-empty.")
        if len(doc_ids) != len(set(doc_ids)):
            raise ValueError("Document IDs must be unique.")
        if any(not isinstance(document.text, str) for document in documents):
            raise TypeError("Document text must be a string.")

        self.documents = tuple(documents)
        self.doc_ids = np.asarray(doc_ids, dtype=str)
        self.k1 = float(k1)
        self.b = float(b)
        self.epsilon = float(epsilon)
        self.tokenizer = tokenizer
        tokenized_corpus = [self.tokenizer(document.text) for document in documents]
        self._index = BM25Okapi(
            tokenized_corpus,
            k1=self.k1,
            b=self.b,
            epsilon=self.epsilon,
        )

    def search(self, query: str, top_k: int) -> list[RetrievalHit]:
        """Return top-k hits ranked by score, then doc_id for exact ties."""
        if top_k <= 0:
            raise ValueError("top_k must be positive.")

        query_tokens = self.tokenizer(query)
        scores = np.asarray(self._index.get_scores(query_tokens), dtype=float)
        if scores.shape != (len(self.documents),):
            raise RuntimeError("BM25 returned an unexpected score vector shape.")

        ranking = np.lexsort((self.doc_ids, -scores))
        selected = ranking[: min(top_k, len(ranking))]
        return [
            RetrievalHit(
                doc_id=str(self.doc_ids[index]),
                score=float(scores[index]),
                rank=rank,
            )
            for rank, index in enumerate(selected, start=1)
        ]
