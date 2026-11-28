from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from support_rag.core.io import sha256_file
from support_rag.retrieval.dense import (
    validate_local_checkpoint,
    PASSAGE_PREFIX,
    QUERY_PREFIX,
    DenseRetriever,
    encode_prefixed_texts,
    l2_normalize,
    validate_embedding_matrix,
)
from support_rag.retrieval.embedding_cache import EmbeddingCache


class FakeEncoder:
    def __init__(self, outputs: list[np.ndarray]) -> None:
        self.outputs = list(outputs)
        self.inputs: list[list[str]] = []
        self.kwargs: list[dict[str, Any]] = []

    def encode(self, inputs: list[str], **kwargs: Any) -> np.ndarray:
        self.inputs.append(list(inputs))
        self.kwargs.append(kwargs)
        return self.outputs.pop(0)


def test_l2_normalization_returns_float32_unit_vectors() -> None:
    normalized = l2_normalize(np.array([[3.0, 4.0], [0.0, 2.0]], dtype=np.float64))

    assert normalized.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(normalized, axis=1), [1.0, 1.0])


@pytest.mark.parametrize(
    "matrix, message",
    [
        (np.array([1.0, 2.0], dtype=np.float32), "2D"),
        (np.array([[0.0, 0.0]], dtype=np.float32), "zero-norm"),
        (np.array([[np.nan, 0.0]], dtype=np.float32), "NaN"),
        (np.array([[np.inf, 0.0]], dtype=np.float32), "NaN or Infinity"),
        (np.array([[1.0, 0.0]], dtype=np.float64), "float32"),
    ],
)
def test_embedding_validation_rejects_invalid_values(
    matrix: np.ndarray, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        validate_embedding_matrix(matrix)


def test_encoding_adds_exactly_one_kind_specific_prefix() -> None:
    encoder = FakeEncoder([np.array([[3.0, 4.0]], dtype=np.float32)])

    result = encode_prefixed_texts(
        encoder,
        ["Nội dung gốc"],
        prefix=QUERY_PREFIX,
        batch_size=8,
        show_progress_bar=False,
    )

    assert encoder.inputs == [["query: Nội dung gốc"]]
    assert encoder.kwargs[0]["normalize_embeddings"] is True
    assert encoder.kwargs[0]["precision"] == "float32"
    np.testing.assert_allclose(np.linalg.norm(result, axis=1), [1.0])


def test_dense_ranking_uses_doc_id_for_exact_score_ties() -> None:
    retriever = DenseRetriever(
        ["doc-z", "doc-a", "doc-other"],
        np.array([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype=np.float32),
    )

    results = retriever.search_batch(
        ["query-1"],
        np.array([[1.0, 0.0]], dtype=np.float32),
        top_k=3,
        query_batch_size=1,
    )["query-1"]

    assert [hit.doc_id for hit in results] == ["doc-a", "doc-z", "doc-other"]
    assert [hit.rank for hit in results] == [1, 2, 3]


def test_dense_retriever_rejects_id_and_dimension_errors() -> None:
    embeddings = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    with pytest.raises(ValueError, match="unique"):
        DenseRetriever(["doc", "doc"], embeddings)

    retriever = DenseRetriever(["doc-1", "doc-2"], embeddings)
    with pytest.raises(ValueError, match="dimension"):
        retriever.search_batch(
            ["query"],
            np.array([[1.0, 0.0, 0.0]], dtype=np.float32),
            top_k=1,
            query_batch_size=1,
        )


def test_embedding_cache_validates_and_invalidates_by_model_or_corpus(
    tmp_path: Path,
) -> None:
    cache = EmbeddingCache(tmp_path / "cache")
    metadata = {
        "model_id": "model-a",
        "model_revision": "rev-a",
        "corpus_sha256": "corpus-a",
        "passage_prefix": PASSAGE_PREFIX,
    }
    embeddings = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    saved = cache.save(metadata, ["doc-1", "doc-2"], embeddings)

    loaded = cache.load(metadata, ["doc-1", "doc-2"])
    assert loaded is not None
    assert loaded.directory == saved.directory
    np.testing.assert_array_equal(loaded.embeddings, embeddings)
    assert cache.load({**metadata, "corpus_sha256": "corpus-b"}, ["doc-1", "doc-2"]) is None
    assert cache.load({**metadata, "model_revision": "rev-b"}, ["doc-1", "doc-2"]) is None
    assert len(list((tmp_path / "cache").iterdir())) == 1


def _write_fake_checkpoint(model_dir: Path, weight: bytes = b"weights") -> None:
    required_files = (
        "model.safetensors",
        "config.json",
        "modules.json",
        "sentence_bert_config.json",
        "tokenizer.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
        "sentencepiece.bpe.model",
        "1_Pooling/config.json",
    )
    for filename in required_files:
        path = model_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(weight if filename == "model.safetensors" else b"{}")


def test_local_checkpoint_validation_accepts_complete_matching_snapshot(
    tmp_path: Path,
) -> None:
    model_dir = tmp_path / "model"
    _write_fake_checkpoint(model_dir)
    expected_sha256 = sha256_file(model_dir / "model.safetensors")

    verified = validate_local_checkpoint(
        model_dir, expected_sha256=expected_sha256
    )

    assert verified["model_safetensors_sha256"] == expected_sha256
    assert verified["model_safetensors_bytes"] == len(b"weights")
    assert verified["directory"] == str(model_dir.resolve())


def test_local_checkpoint_validation_rejects_checksum_mismatch(
    tmp_path: Path,
) -> None:
    model_dir = tmp_path / "model"
    _write_fake_checkpoint(model_dir)

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        validate_local_checkpoint(model_dir, expected_sha256="0" * 64)


def test_local_checkpoint_validation_rejects_missing_file(tmp_path: Path) -> None:
    model_dir = tmp_path / "model"
    _write_fake_checkpoint(model_dir)
    (model_dir / "tokenizer.json").unlink()

    with pytest.raises(FileNotFoundError, match="tokenizer.json"):
        validate_local_checkpoint(
            model_dir,
            expected_sha256=sha256_file(model_dir / "model.safetensors"),
        )
