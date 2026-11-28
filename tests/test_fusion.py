from __future__ import annotations

import math

import pytest

from support_rag.retrieval.fusion import RankedHit, reciprocal_rank_fusion


def _hits(*doc_ids: str) -> tuple[RankedHit, ...]:
    return tuple(
        RankedHit(doc_id=doc_id, rank=rank)
        for rank, doc_id in enumerate(doc_ids, start=1)
    )


def test_rrf_formula_uses_one_based_ranks() -> None:
    fused = reciprocal_rank_fusion(
        {"bm25": _hits("doc-a", "doc-b"), "dense": _hits("doc-b", "doc-a")},
        rrf_k=60,
    )

    assert [hit.doc_id for hit in fused] == ["doc-a", "doc-b"]
    assert math.isclose(fused[0].fusion_score, 1 / 61 + 1 / 62)
    assert [hit.final_rank for hit in fused] == [1, 2]


def test_rrf_keeps_docs_present_in_only_one_source_and_deduplicates_union() -> None:
    fused = reciprocal_rank_fusion(
        {
            "bm25": _hits("shared", "bm25-only"),
            "dense": _hits("shared", "dense-only"),
        },
        rrf_k=60,
    )

    assert [hit.doc_id for hit in fused] == ["shared", "bm25-only", "dense-only"]
    assert fused[0].source_ranks == {"bm25": 1, "dense": 1}
    assert fused[1].source_ranks == {"bm25": 2, "dense": None}
    assert fused[2].source_ranks == {"bm25": None, "dense": 2}


def test_rrf_tie_breaks_by_ascending_doc_id() -> None:
    fused = reciprocal_rank_fusion(
        {"bm25": _hits("doc-z"), "dense": _hits("doc-a")}, rrf_k=60
    )

    assert [hit.doc_id for hit in fused] == ["doc-a", "doc-z"]


def test_rrf_supports_empty_rankings() -> None:
    assert reciprocal_rank_fusion({}, rrf_k=60) == ()
    assert reciprocal_rank_fusion(
        {"bm25": (), "dense": ()}, rrf_k=60
    ) == ()


@pytest.mark.parametrize(
    "ranking, message",
    [
        ((RankedHit("doc", 0),), "invalid rank"),
        ((RankedHit("doc", 2),), "start at 1"),
        ((RankedHit("doc", 1), RankedHit("doc", 2)), "duplicate document"),
    ],
)
def test_rrf_rejects_invalid_ranks_and_duplicate_docs(
    ranking: tuple[RankedHit, ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        reciprocal_rank_fusion({"bm25": ranking}, rrf_k=60)


def test_rrf_rejects_document_outside_corpus() -> None:
    with pytest.raises(ValueError, match="outside corpus"):
        reciprocal_rank_fusion(
            {"bm25": _hits("unknown")},
            rrf_k=60,
            corpus_doc_ids={"known"},
        )


def test_rrf_rejects_invalid_parameters() -> None:
    with pytest.raises(ValueError, match="non-negative integer"):
        reciprocal_rank_fusion({"bm25": ()}, rrf_k=-1)
    with pytest.raises(ValueError, match="top_k"):
        reciprocal_rank_fusion({"bm25": ()}, rrf_k=60, top_k=0)


def test_fusion_hit_output_contains_required_source_ranks() -> None:
    hit = reciprocal_rank_fusion(
        {"bm25": _hits("doc"), "dense": ()}, rrf_k=60
    )[0]

    assert hit.to_dict(("bm25", "dense")) == {
        "doc_id": "doc",
        "fusion_score": 1 / 61,
        "final_rank": 1,
        "bm25_rank": 1,
        "dense_rank": None,
    }
