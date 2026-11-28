"""Tests for BM25 preprocessing ablation tokenizers."""

from __future__ import annotations

import unicodedata

import pytest

from support_rag.retrieval.preprocessing import (
    get_tokenizer_spec,
    normalize_unicode_and_punctuation,
    unicode_punctuation_tokenize,
    vietnamese_word_segment_tokenize,
)


def test_e0_matches_original_baseline() -> None:
    tokenizer = get_tokenizer_spec("E0").tokenize
    assert tokenizer("  Hoàn tiền được không? ") == [
        "hoàn",
        "tiền",
        "được",
        "không?",
    ]


def test_unicode_nfc_and_punctuation_handling() -> None:
    decomposed = unicodedata.normalize("NFD", "Hoàn tiền được không?")
    normalized = normalize_unicode_and_punctuation(decomposed)

    assert unicodedata.is_normalized("NFC", normalized)
    assert unicode_punctuation_tokenize(decomposed) == [
        "hoàn",
        "tiền",
        "được",
        "không",
    ]


def test_e1_preserves_vietnamese_diacritics() -> None:
    assert unicode_punctuation_tokenize("ĐIỆN-THOẠI, bảo hành!") == [
        "điện",
        "thoại",
        "bảo",
        "hành",
    ]


def test_vietnamese_word_segmentation() -> None:
    assert vietnamese_word_segment_tokenize(
        "chính sách bảo hành sản phẩm"
    ) == ["chính_sách", "bảo_hành", "sản_phẩm"]


@pytest.mark.parametrize(
    "tokenizer_name", ("E0", "E1", "E2")
)
def test_same_tokenizer_is_deterministic_for_query_and_document(
    tokenizer_name: str,
) -> None:
    tokenizer = get_tokenizer_spec(tokenizer_name).tokenize
    text = "Chính sách hoàn-tiền?"
    assert tokenizer(text) == tokenizer(text)


@pytest.mark.parametrize("tokenizer_name", ("E0", "E1", "E2"))
def test_empty_and_whitespace_input(tokenizer_name: str) -> None:
    tokenizer = get_tokenizer_spec(tokenizer_name).tokenize
    assert tokenizer("") == []
    assert tokenizer("  \t\n ") == []


def test_non_string_input_rejected() -> None:
    with pytest.raises(TypeError):
        unicode_punctuation_tokenize(None)  # type: ignore[arg-type]
