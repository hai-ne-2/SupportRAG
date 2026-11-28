"""Replaceable text preprocessing configurations for BM25 ablations."""

from __future__ import annotations

import importlib.metadata
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from support_rag.retrieval.bm25 import lowercase_whitespace_tokenize


@dataclass(frozen=True)
class TokenizerSpec:
    """One named tokenizer and its reproducibility metadata."""

    experiment_id: str
    name: str
    tokenize: Callable[[str], list[str]]
    metadata: dict[str, Any]


def normalize_unicode_and_punctuation(text: str) -> str:
    """Lowercase, normalize NFC and replace Unicode punctuation with spaces."""
    if not isinstance(text, str):
        raise TypeError(f"Expected text to be str, received {type(text).__name__}.")
    normalized = unicodedata.normalize("NFC", text).lower()
    return "".join(
        " " if unicodedata.category(character).startswith("P") else character
        for character in normalized
    )


def unicode_punctuation_tokenize(text: str) -> list[str]:
    """E1: NFC + lowercase + Unicode-punctuation separation + whitespace split."""
    return normalize_unicode_and_punctuation(text).split()


def vietnamese_word_segment_tokenize(text: str) -> list[str]:
    """E2: E1 normalization followed by Underthesea word segmentation."""
    from underthesea import word_tokenize

    normalized = normalize_unicode_and_punctuation(text)
    if not normalized.strip():
        return []
    segmented = word_tokenize(normalized, format="text")
    return str(segmented).split()


def get_tokenizer_spec(experiment_id: str) -> TokenizerSpec:
    """Return an E0/E1/E2 tokenizer with explicit metadata."""
    normalized_id = experiment_id.upper()
    common = {
        "lowercase": True,
        "preserve_vietnamese_diacritics": True,
        "stopword_removal": False,
    }
    if normalized_id == "E0":
        return TokenizerSpec(
            experiment_id="E0",
            name="original_lowercase_whitespace",
            tokenize=lowercase_whitespace_tokenize,
            metadata={
                **common,
                "unicode_normalization": None,
                "punctuation_handling": "unchanged",
                "word_segmentation": False,
                "tokenization": "Python str.lower().split()",
            },
        )
    if normalized_id == "E1":
        return TokenizerSpec(
            experiment_id="E1",
            name="nfc_punctuation_whitespace",
            tokenize=unicode_punctuation_tokenize,
            metadata={
                **common,
                "unicode_normalization": "NFC",
                "punctuation_handling": (
                    "replace every Unicode P* category character with a space"
                ),
                "word_segmentation": False,
                "tokenization": "normalized text split with Python str.split()",
            },
        )
    if normalized_id == "E2":
        return TokenizerSpec(
            experiment_id="E2",
            name="nfc_punctuation_underthesea",
            tokenize=vietnamese_word_segment_tokenize,
            metadata={
                **common,
                "unicode_normalization": "NFC",
                "punctuation_handling": (
                    "replace every Unicode P* category character with a space"
                ),
                "word_segmentation": True,
                "tokenization": "underthesea.word_tokenize(format='text')",
                "dependency": {
                    "name": "underthesea",
                    "version": importlib.metadata.version("underthesea"),
                    "external_model_download": False,
                },
            },
        )
    raise ValueError(f"Unknown preprocessing experiment: {experiment_id}")
