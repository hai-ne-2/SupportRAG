"""Immutable, content-addressed local cache for corpus embeddings."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from support_rag.core.io import sha256_file
from support_rag.retrieval.dense import validate_embedding_matrix


@dataclass(frozen=True)
class EmbeddingCacheEntry:
    embeddings: np.ndarray
    doc_ids: tuple[str, ...]
    metadata: dict[str, Any]
    directory: Path


def embedding_cache_key(expected_metadata: Mapping[str, Any]) -> str:
    """Build a stable key from every semantic cache compatibility field."""
    canonical = json.dumps(
        expected_metadata,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class EmbeddingCache:
    """Store each incompatible embedding configuration in a separate directory."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def directory_for(self, expected_metadata: Mapping[str, Any]) -> Path:
        return self.root / embedding_cache_key(expected_metadata)

    def load(
        self,
        expected_metadata: Mapping[str, Any],
        expected_doc_ids: Sequence[str],
    ) -> EmbeddingCacheEntry | None:
        directory = self.directory_for(expected_metadata)
        if not directory.is_dir():
            return None

        metadata_path = directory / "metadata.json"
        doc_ids_path = directory / "doc_ids.json"
        embeddings_path = directory / "embeddings.npy"
        if not all(path.is_file() for path in (metadata_path, doc_ids_path, embeddings_path)):
            raise ValueError(f"Incomplete embedding cache: {directory}")

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        for key, expected_value in expected_metadata.items():
            if metadata.get(key) != expected_value:
                raise ValueError(f"Embedding cache metadata mismatch for {key!r}.")

        doc_ids_value = json.loads(doc_ids_path.read_text(encoding="utf-8"))
        if not isinstance(doc_ids_value, list) or not all(
            isinstance(doc_id, str) for doc_id in doc_ids_value
        ):
            raise ValueError("Embedding cache document IDs are invalid.")
        doc_ids = tuple(doc_ids_value)
        if doc_ids != tuple(expected_doc_ids):
            raise ValueError("Embedding cache document order does not match the corpus.")

        # Cache KB mới bật checksum; cache CSConDa cũ không cần ghi lại metadata.
        if metadata.get("embeddings_integrity") == "sha256":
            if metadata.get("embeddings_sha256") != sha256_file(embeddings_path):
                raise ValueError(f"Embedding cache SHA-256 mismatch: {embeddings_path}")

        embeddings = np.load(embeddings_path, allow_pickle=False)
        validate_embedding_matrix(
            embeddings,
            expected_rows=len(doc_ids),
            expected_dimension=int(metadata["embedding_dimension"]),
            require_unit_norm=True,
        )
        return EmbeddingCacheEntry(
            embeddings=embeddings,
            doc_ids=doc_ids,
            metadata=metadata,
            directory=directory,
        )

    def save(
        self,
        expected_metadata: Mapping[str, Any],
        doc_ids: Sequence[str],
        embeddings: np.ndarray,
    ) -> EmbeddingCacheEntry:
        matrix = validate_embedding_matrix(
            np.asarray(embeddings),
            expected_rows=len(doc_ids),
            require_unit_norm=True,
        )
        if len(doc_ids) != len(set(doc_ids)):
            raise ValueError("Cannot cache duplicate document IDs.")

        target = self.directory_for(expected_metadata)
        if target.exists():
            existing = self.load(expected_metadata, doc_ids)
            if existing is None:  # pragma: no cover - guarded by target.exists()
                raise RuntimeError("Cache directory disappeared while saving.")
            return existing

        self.root.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".embedding-cache-", dir=self.root))
        try:
            metadata = {
                **dict(expected_metadata),
                "embedding_dimension": int(matrix.shape[1]),
                "document_count": len(doc_ids),
                "dtype": str(matrix.dtype),
            }
            with (temporary / "embeddings.npy").open("wb") as output_file:
                np.save(output_file, matrix, allow_pickle=False)
            if metadata.get("embeddings_integrity") == "sha256":
                metadata["embeddings_sha256"] = sha256_file(temporary / "embeddings.npy")
            (temporary / "doc_ids.json").write_text(
                json.dumps(list(doc_ids), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            (temporary / "metadata.json").write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True)
                + "\n",
                encoding="utf-8",
            )
            temporary.replace(target)
        except Exception:
            shutil.rmtree(temporary, ignore_errors=True)
            raise

        loaded = self.load(expected_metadata, doc_ids)
        if loaded is None:  # pragma: no cover - write followed by mandatory read
            raise RuntimeError("Embedding cache was not written.")
        return loaded
