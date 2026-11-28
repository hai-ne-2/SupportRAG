"""Rank-only fusion primitives for hybrid retrieval."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class RankedHit:
    """A document and its one-based rank in a source retriever."""

    doc_id: str
    rank: int


@dataclass(frozen=True)
class FusionHit:
    """One document in the deterministic Reciprocal Rank Fusion ranking."""

    doc_id: str
    fusion_score: float
    final_rank: int
    source_ranks: dict[str, int | None]

    def to_dict(self, source_names: Sequence[str]) -> dict[str, object]:
        return {
            "doc_id": self.doc_id,
            "fusion_score": self.fusion_score,
            "final_rank": self.final_rank,
            **{
                f"{source_name}_rank": self.source_ranks[source_name]
                for source_name in source_names
            },
        }


def _validate_ranking(source_name: str, ranking: Sequence[RankedHit]) -> None:
    doc_ids: set[str] = set()
    for expected_rank, hit in enumerate(ranking, start=1):
        if not isinstance(hit.rank, int) or isinstance(hit.rank, bool) or hit.rank <= 0:
            raise ValueError(f"{source_name} contains an invalid rank: {hit.rank!r}.")
        if hit.rank != expected_rank:
            raise ValueError(
                f"{source_name} ranks must be contiguous and start at 1; "
                f"expected {expected_rank}, received {hit.rank}."
            )
        if not isinstance(hit.doc_id, str) or not hit.doc_id:
            raise ValueError(f"{source_name} contains an empty document ID.")
        if hit.doc_id in doc_ids:
            raise ValueError(
                f"{source_name} contains duplicate document ID {hit.doc_id!r}."
            )
        doc_ids.add(hit.doc_id)


def reciprocal_rank_fusion(
    rankings: Mapping[str, Sequence[RankedHit]],
    *,
    rrf_k: int = 60,
    top_k: int | None = None,
    corpus_doc_ids: set[str] | None = None,
) -> tuple[FusionHit, ...]:
    """Fuse rankings by rank only, with deterministic doc-ID tie-breaking.

    A missing document contributes zero for that source. The returned ranking is
    over the candidate union; ``top_k`` only truncates after all scores are
    computed.
    """
    if not isinstance(rrf_k, int) or isinstance(rrf_k, bool) or rrf_k < 0:
        raise ValueError("rrf_k must be a non-negative integer.")
    if top_k is not None and top_k <= 0:
        raise ValueError("top_k must be positive when provided.")
    if not rankings:
        return ()

    source_names = tuple(rankings)
    ranks_by_doc: dict[str, dict[str, int]] = {}
    scores: dict[str, float] = {}
    for source_name, ranking in rankings.items():
        _validate_ranking(source_name, ranking)
        for hit in ranking:
            if corpus_doc_ids is not None and hit.doc_id not in corpus_doc_ids:
                raise ValueError(
                    f"{source_name} references document outside corpus: {hit.doc_id}."
                )
            ranks_by_doc.setdefault(hit.doc_id, {})[source_name] = hit.rank
            scores[hit.doc_id] = scores.get(hit.doc_id, 0.0) + 1.0 / (
                rrf_k + hit.rank
            )

    ordered_doc_ids = sorted(scores, key=lambda doc_id: (-scores[doc_id], doc_id))
    if top_k is not None:
        ordered_doc_ids = ordered_doc_ids[:top_k]
    return tuple(
        FusionHit(
            doc_id=doc_id,
            fusion_score=scores[doc_id],
            final_rank=rank,
            source_ranks={
                source_name: ranks_by_doc[doc_id].get(source_name)
                for source_name in source_names
            },
        )
        for rank, doc_id in enumerate(ordered_doc_ids, start=1)
    )
