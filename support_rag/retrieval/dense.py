"""Dense embedding validation, E5 encoding and exact cosine retrieval."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from support_rag.core.io import sha256_file
from support_rag.core.models import RetrievalHit


QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


def validate_local_checkpoint(
    model_dir: Path,
    *,
    expected_sha256: str,
) -> dict[str, Any]:
    """Validate all files required to load the pinned checkpoint offline."""
    resolved = model_dir.expanduser().resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Local model directory does not exist: {resolved}")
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
    missing = [filename for filename in required_files if not (resolved / filename).is_file()]
    if missing:
        raise FileNotFoundError(f"Local checkpoint is missing files: {missing}")
    weight_path = resolved / "model.safetensors"
    actual_sha256 = sha256_file(weight_path)
    if actual_sha256 != expected_sha256:
        raise ValueError(
            "Local model.safetensors SHA-256 mismatch: "
            f"expected={expected_sha256}, actual={actual_sha256}."
        )
    if weight_path.stat().st_size <= 0:
        raise ValueError("Local model.safetensors is empty.")
    return {
        "directory": str(resolved),
        "model_safetensors_sha256": actual_sha256,
        "model_safetensors_bytes": weight_path.stat().st_size,
        "required_files_verified": list(required_files),
    }


def pooling_metadata(model: Any) -> dict[str, Any]:
    """Describe the pooling module actually loaded from the model artifact."""
    for module in model:
        if module.__class__.__name__ != "Pooling":
            continue
        config = module.get_config_dict()
        if isinstance(config.get("pooling_mode"), str):
            enabled_modes = [config["pooling_mode"]]
        else:
            enabled_modes = sorted(
                key.removeprefix("pooling_mode_")
                for key, enabled in config.items()
                if key.startswith("pooling_mode_") and enabled is True
            )
        return {
            "module": f"{module.__class__.__module__}.{module.__class__.__name__}",
            "enabled_modes": enabled_modes,
        }
    raise ValueError("Loaded model does not expose a Sentence Transformers Pooling module.")


class SentenceEncoder(Protocol):
    """Minimal Sentence Transformers-compatible encoding interface."""

    def encode(
        self,
        inputs: Sequence[str],
        *,
        batch_size: int,
        show_progress_bar: bool,
        convert_to_numpy: bool,
        normalize_embeddings: bool,
        precision: str,
    ) -> Any: ...


def validate_embedding_matrix(
    embeddings: np.ndarray,
    *,
    expected_rows: int | None = None,
    expected_dimension: int | None = None,
    require_unit_norm: bool = False,
) -> np.ndarray:
    """Validate shape, float32 dtype, finite values and non-zero row norms."""
    matrix = np.asarray(embeddings)
    if matrix.ndim != 2:
        raise ValueError(f"Embeddings must be 2D, received shape {matrix.shape}.")
    if expected_rows is not None and matrix.shape[0] != expected_rows:
        raise ValueError(
            f"Expected {expected_rows} embedding rows, received {matrix.shape[0]}."
        )
    if expected_dimension is not None and matrix.shape[1] != expected_dimension:
        raise ValueError(
            f"Expected embedding dimension {expected_dimension}, "
            f"received {matrix.shape[1]}."
        )
    if matrix.dtype != np.float32:
        raise ValueError(f"Embeddings must use float32, received {matrix.dtype}.")
    if not np.isfinite(matrix).all():
        raise ValueError("Embeddings contain NaN or Infinity.")

    norms = np.linalg.norm(matrix, axis=1)
    if np.any(norms == 0):
        raise ValueError("Embeddings contain a zero-norm vector.")
    if require_unit_norm and not np.allclose(norms, 1.0, rtol=1e-4, atol=1e-5):
        raise ValueError("Embeddings are not L2-normalized.")
    return matrix


def l2_normalize(embeddings: np.ndarray) -> np.ndarray:
    """Return row-wise L2-normalized float32 embeddings."""
    matrix = np.asarray(embeddings, dtype=np.float32)
    validate_embedding_matrix(matrix)
    normalized = matrix / np.linalg.norm(matrix, axis=1, keepdims=True)
    normalized = np.asarray(normalized, dtype=np.float32)
    validate_embedding_matrix(normalized, require_unit_norm=True)
    return normalized


def prefix_texts(texts: Sequence[str], prefix: str) -> list[str]:
    """Add one explicit E5 prefix to each otherwise unmodified source text."""
    if prefix not in {QUERY_PREFIX, PASSAGE_PREFIX}:
        raise ValueError(f"Unsupported E5 prefix: {prefix!r}")
    if any(not isinstance(text, str) for text in texts):
        raise TypeError("All texts must be strings.")
    return [f"{prefix}{text}" for text in texts]


def encode_prefixed_texts(
    encoder: SentenceEncoder,
    texts: Sequence[str],
    *,
    prefix: str,
    batch_size: int,
    show_progress_bar: bool,
) -> np.ndarray:
    """Encode one text kind with the required E5 prefix and unit normalization."""
    if not texts:
        raise ValueError("At least one text is required for encoding.")
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    prefixed = prefix_texts(texts, prefix)
    encoded = encoder.encode(
        prefixed,
        batch_size=batch_size,
        show_progress_bar=show_progress_bar,
        convert_to_numpy=True,
        normalize_embeddings=True,
        precision="float32",
    )
    matrix = np.asarray(encoded, dtype=np.float32)
    validate_embedding_matrix(matrix, expected_rows=len(texts))
    return l2_normalize(matrix)


class DenseRetriever:
    """Exact dot-product search over normalized float32 document embeddings."""

    def __init__(
        self,
        doc_ids: Sequence[str],
        document_embeddings: np.ndarray,
    ) -> None:
        if not doc_ids:
            raise ValueError("At least one document is required.")
        if any(not doc_id for doc_id in doc_ids):
            raise ValueError("Document IDs must be non-empty.")
        if len(doc_ids) != len(set(doc_ids)):
            raise ValueError("Document IDs must be unique.")
        matrix = validate_embedding_matrix(
            np.asarray(document_embeddings),
            expected_rows=len(doc_ids),
            require_unit_norm=True,
        )
        self.doc_ids = np.asarray(doc_ids, dtype=str)
        self.document_embeddings = matrix
        self.dimension = matrix.shape[1]

    def search_batch(
        self,
        query_ids: Sequence[str],
        query_embeddings: np.ndarray,
        *,
        top_k: int,
        query_batch_size: int,
    ) -> dict[str, list[RetrievalHit]]:
        """Rank query batches by cosine score, then doc_id for exact ties."""
        if top_k <= 0:
            raise ValueError("top_k must be positive.")
        if query_batch_size <= 0:
            raise ValueError("query_batch_size must be positive.")
        if len(query_ids) != len(set(query_ids)):
            raise ValueError("Query IDs must be unique.")
        matrix = validate_embedding_matrix(
            np.asarray(query_embeddings),
            expected_rows=len(query_ids),
            expected_dimension=self.dimension,
            require_unit_norm=True,
        )

        rankings: dict[str, list[RetrievalHit]] = {}
        limit = min(top_k, len(self.doc_ids))
        for start in range(0, len(query_ids), query_batch_size):
            stop = min(start + query_batch_size, len(query_ids))
            scores = matrix[start:stop] @ self.document_embeddings.T
            for offset, score_row in enumerate(scores):
                order = np.lexsort((self.doc_ids, -score_row))[:limit]
                query_id = query_ids[start + offset]
                rankings[query_id] = [
                    RetrievalHit(
                        doc_id=str(self.doc_ids[index]),
                        score=float(score_row[index]),
                        rank=rank,
                    )
                    for rank, index in enumerate(order, start=1)
                ]
        return rankings
