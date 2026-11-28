"""Tests for deterministic BM25 ranking."""

from __future__ import annotations

from support_rag.retrieval.bm25 import (
    BM25Retriever,
    Document,
    lowercase_whitespace_tokenize,
)


def test_lowercase_whitespace_tokenization_preserves_diacritics() -> None:
    assert lowercase_whitespace_tokenize("  ĐIỆN   thoại\nTỐT ") == [
        "điện",
        "thoại",
        "tốt",
    ]


def test_bm25_ranks_matching_document_first() -> None:
    retriever = BM25Retriever(
        (
            Document("doc-a", "chính sách đổi trả sản phẩm"),
            Document("doc-b", "cách đặt lại mật khẩu tài khoản"),
            Document("doc-c", "bảng giá dịch vụ doanh nghiệp"),
        )
    )

    hits = retriever.search("quên mật khẩu", top_k=3)

    assert hits[0].doc_id == "doc-b"
    assert [hit.rank for hit in hits] == [1, 2, 3]
    assert hits[0].score > hits[1].score


def test_equal_scores_use_doc_id_as_tie_breaker() -> None:
    retriever = BM25Retriever(
        (
            Document("doc-z", "nội dung không liên quan"),
            Document("doc-a", "văn bản khác"),
            Document("doc-m", "thông tin chung"),
        )
    )

    hits = retriever.search("từ-không-tồn-tại", top_k=3)

    assert [hit.doc_id for hit in hits] == ["doc-a", "doc-m", "doc-z"]
    assert all(hit.score == 0.0 for hit in hits)


def test_custom_tokenizer_is_used_for_corpus_and_query() -> None:
    calls: list[str] = []

    def recording_tokenizer(text: str) -> list[str]:
        calls.append(text)
        return text.lower().split()

    retriever = BM25Retriever(
        (Document("d1", "một tài liệu"), Document("d2", "tài liệu khác")),
        tokenizer=recording_tokenizer,
    )
    retriever.search("TÀI LIỆU", top_k=1)

    assert calls == ["một tài liệu", "tài liệu khác", "TÀI LIỆU"]
