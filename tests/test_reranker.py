"""Reranking tests use synthetic data and never load model weights."""

from __future__ import annotations

import numpy as np
import pytest

from support_rag.retrieval.fusion import RankedHit
from support_rag.retrieval.reranker import (
    Candidate,
    candidate_union,
    candidate_union_hash,
    count_truncated_pairs,
    rerank_candidates,
    validate_local_checkpoint,
)


def hits(*ids: str) -> tuple[RankedHit, ...]:
    return tuple(RankedHit(doc_id, rank) for rank, doc_id in enumerate(ids, 1))


class FakeTokenizer:
    def __call__(self, queries, documents, **kwargs):
        return {"length": [len(q.split()) + len(d.split()) + 3 for q, d in zip(queries, documents, strict=True)]}


class FakeScorer:
    tokenizer = FakeTokenizer()

    def __init__(self, scores: list[float], *, fail_after: int | None = None) -> None:
        self.scores = scores
        self.calls: list[list[tuple[str, str]]] = []
        self.fail_after = fail_after

    def predict(self, pairs, **kwargs):
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise KeyboardInterrupt
        self.calls.append(pairs)
        return np.asarray(self.scores[: len(pairs)])


def test_candidate_union_deduplicates_and_preserves_rrf_mapping() -> None:
    bm25 = hits(*[f"d{i}" for i in range(10)])
    dense = hits(*[f"d{i}" for i in range(1, 11)])
    corpus = {f"d{i}": f"passage {i}" for i in range(11)}

    union = candidate_union(bm25, dense, corpus, {"d0": 1, "d1": 2})

    assert len(union) == 11
    assert [item.doc_id for item in union] == [f"d{i}" for i in range(11)]
    assert union[0].rrf_rank == 1
    assert union[-1].rrf_rank is None
    assert union[-1].text == "passage 10"


def test_candidate_union_accepts_twenty_distinct_documents() -> None:
    bm25 = hits(*[f"d{i}" for i in range(10)])
    dense = hits(*[f"d{i}" for i in range(10, 20)])
    corpus = {f"d{i}": f"passage {i}" for i in range(20)}
    union = candidate_union(bm25, dense, corpus, {"d0": 1})
    assert len(union) == 20
    ranked, _ = rerank_candidates(
        FakeScorer([float(i) for i in range(20)]), "q", union,
        batch_size=4, max_length=16, top_k=10,
    )
    assert len(ranked) == 10
    assert ranked[0]["doc_id"] == "d19"
    assert [hit["final_rank"] for hit in ranked] == list(range(1, 11))


@pytest.mark.parametrize(
    "bad_hits, expected",
    [
        (hits(*(["d0"] * 10)), "Duplicate document ID"),
        (hits(*[f"missing{i}" for i in range(10)]), "absent from corpus"),
        ((RankedHit("d0", 0),) + hits(*[f"d{i}" for i in range(1, 10)]), "start at 1"),
    ],
)
def test_candidate_union_rejects_bad_source_rankings(bad_hits, expected) -> None:
    corpus = {f"d{i}": str(i) for i in range(10)}
    with pytest.raises(ValueError, match=expected):
        candidate_union(bad_hits, hits(*corpus), corpus, {})


def test_pair_scoring_preserves_document_mapping_and_tie_break() -> None:
    candidates = [Candidate("doc-z", "alpha beta", 3), Candidate("doc-a", "gamma", None)]
    scorer = FakeScorer([2.0, 2.0])

    ranked, truncated = rerank_candidates(
        scorer, "question", candidates, batch_size=2, max_length=6, top_k=1
    )

    assert scorer.calls == [[("question", "alpha beta"), ("question", "gamma")]]
    assert ranked == [{"doc_id": "doc-a", "original_rrf_rank": None, "reranker_score": 2.0, "final_rank": 1}]
    assert truncated == 0


@pytest.mark.parametrize("scores", [[float("nan"), 0.0], [float("inf"), 0.0], [1.0]])
def test_reranker_rejects_nonfinite_or_wrong_score_count(scores) -> None:
    scorer = FakeScorer(scores)
    candidates = [Candidate("d0", "a", 1), Candidate("d1", "b", 2)]
    with pytest.raises(ValueError, match="finite scalar"):
        rerank_candidates(scorer, "q", candidates, batch_size=2, max_length=8)


def test_truncation_tracking_counts_pairs_above_limit() -> None:
    pairs = [("one two", "three four"), ("one", "two")]
    assert count_truncated_pairs(FakeTokenizer(), pairs, max_length=6) == 1


def test_candidate_hash_changes_with_order_and_not_qrels() -> None:
    first = candidate_union_hash({"q": ["d1", "d2"]})
    assert first != candidate_union_hash({"q": ["d2", "d1"]})


def test_missing_local_checkpoint_is_explicit(tmp_path) -> None:
    with pytest.raises(FileNotFoundError, match="incomplete"):
        validate_local_checkpoint(tmp_path)


