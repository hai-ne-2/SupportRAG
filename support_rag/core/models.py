"""Existing data contracts shared by retrieval, serving, and generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Document:
    """A searchable corpus document."""

    doc_id: str
    text: str


@dataclass(frozen=True)
class RetrievalHit:
    """One ranked retrieval result."""

    doc_id: str
    score: float
    rank: int

    def to_dict(self) -> dict[str, str | float | int]:
        return {"doc_id": self.doc_id, "score": self.score, "rank": self.rank}


SearchMode = Literal["fast", "quality"]


@dataclass(frozen=True)
class SearchHit:
    rank: int
    doc_id: str
    text: str
    score: float


@dataclass(frozen=True)
class SearchOutput:
    query: str
    mode: SearchMode
    results: tuple[SearchHit, ...]
    score_type: str
    candidate_count: int
    truncated_pairs: int
    timings_ms: dict[str, float]
