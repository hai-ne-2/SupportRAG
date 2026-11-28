"""Cross-encoder pair scoring and deterministic reranking primitives."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from support_rag.core.io import sha256_file
from support_rag.retrieval.fusion import RankedHit


MODEL_ID = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
MODEL_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
MODEL_SHA256 = "5daeca2481a76b5976a2bdc32f0a78532b6716da4f8cd3ff59460ef8d2f359b4"


class PairScorer(Protocol):
    tokenizer: Any

    def predict(self, pairs: list[tuple[str, str]], **kwargs: Any) -> Any: ...


@dataclass(frozen=True)
class Candidate:
    doc_id: str
    text: str
    rrf_rank: int | None


def candidate_union(
    bm25: Sequence[RankedHit],
    dense: Sequence[RankedHit],
    corpus: Mapping[str, str],
    rrf_ranks: Mapping[str, int],
    *,
    expected_count: int = 10,
) -> tuple[Candidate, ...]:
    """Preserve retriever order, add each document once, never consult qrels."""
    # Benchmark cũ vẫn mặc định Top-10; KB nhỏ truyền min(10, số chunks).
    if type(expected_count) is not int or not 1 <= expected_count <= 10:
        raise ValueError("expected_count must be in 1..10.")
    if len(bm25) != expected_count or len(dense) != expected_count:
        raise ValueError(f"Both input rankings must contain exactly {expected_count} documents.")
    result: list[Candidate] = []
    seen: set[str] = set()
    for name, ranking in (("BM25", bm25), ("Dense", dense)):
        local_seen: set[str] = set()
        for expected_rank, hit in enumerate(ranking, start=1):
            if hit.rank != expected_rank or isinstance(hit.rank, bool):
                raise ValueError(f"{name} ranks must start at 1 and be contiguous.")
            if hit.doc_id in local_seen:
                raise ValueError(f"Duplicate document ID within {name} ranking: {hit.doc_id}.")
            local_seen.add(hit.doc_id)
            if hit.doc_id not in corpus:
                raise ValueError(f"Candidate document is absent from corpus: {hit.doc_id}.")
            if hit.doc_id not in seen:
                seen.add(hit.doc_id)
                result.append(Candidate(hit.doc_id, corpus[hit.doc_id], rrf_ranks.get(hit.doc_id)))
    if not expected_count <= len(result) <= 2 * expected_count:
        raise ValueError(f"Candidate union size is outside {expected_count}..{2 * expected_count}.")
    if not set(rrf_ranks).issubset(seen):
        raise ValueError("RRF ranking contains a document outside candidate union.")
    return tuple(result)


def candidate_union_hash(candidate_ids: Mapping[str, Sequence[str]]) -> str:
    """Hash query IDs and ordered union IDs independently of qrels and text."""
    digest = hashlib.sha256()
    for query_id in sorted(candidate_ids):
        digest.update(
            json.dumps(
                [query_id, list(candidate_ids[query_id])],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8") + b"\n"
        )
    return digest.hexdigest()


def count_truncated_pairs(
    tokenizer: Any, pairs: Sequence[tuple[str, str]], max_length: int
) -> int:
    """Count untruncated pair token lengths above the configured limit."""
    if max_length <= 0:
        raise ValueError("max_length must be positive.")
    if not pairs:
        return 0
    encoded = tokenizer(
        [pair[0] for pair in pairs],
        [pair[1] for pair in pairs],
        add_special_tokens=True,
        truncation=False,
        padding=False,
        return_length=True,
    )
    lengths = encoded["length"]
    if len(lengths) != len(pairs):
        raise ValueError("Tokenizer returned an unexpected number of pair lengths.")
    return sum(int(length) > max_length for length in lengths)


def rerank_candidates(
    scorer: PairScorer,
    query_text: str,
    candidates: Sequence[Candidate],
    *,
    batch_size: int,
    max_length: int,
    top_k: int = 10,
) -> tuple[list[dict[str, Any]], int]:
    """Score complete pairs with raw logits and return deterministic Top-K."""
    if batch_size <= 0 or top_k <= 0 or max_length <= 0:
        raise ValueError("batch_size, max_length and top_k must be positive.")
    if not candidates:
        raise ValueError("At least one candidate is required.")
    doc_ids = [candidate.doc_id for candidate in candidates]
    if len(doc_ids) != len(set(doc_ids)):
        raise ValueError("Candidate document IDs must be unique.")
    pairs = [(query_text, candidate.text) for candidate in candidates]
    truncated = count_truncated_pairs(scorer.tokenizer, pairs, max_length)
    import torch

    with torch.inference_mode():
        raw_scores = scorer.predict(
            pairs,
            batch_size=batch_size,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
    scores = np.asarray(raw_scores, dtype=np.float64)
    if scores.shape != (len(candidates),) or not np.isfinite(scores).all():
        raise ValueError("Cross-encoder must return one finite scalar per candidate.")
    order = sorted(range(len(candidates)), key=lambda index: (-float(scores[index]), doc_ids[index]))
    ranked = [
        {
            "doc_id": doc_ids[index],
            "original_rrf_rank": candidates[index].rrf_rank,
            "reranker_score": float(scores[index]),
            "final_rank": rank,
        }
        for rank, index in enumerate(order[:top_k], start=1)
    ]
    return ranked, truncated


def validate_local_checkpoint(model_dir: Path) -> dict[str, Any]:
    """Verify all model files and inspect safetensors before loading."""
    from safetensors import safe_open

    required = (
        "config.json", "model.safetensors", "tokenizer.json",
        "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model",
    )
    missing = [filename for filename in required if not (model_dir / filename).is_file()]
    if missing:
        raise FileNotFoundError(f"Reranker checkpoint is incomplete: {missing}")
    config = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
    if (
        config.get("model_type") != "xlm-roberta"
        or config.get("architectures") != ["XLMRobertaForSequenceClassification"]
        or len(config.get("id2label", {})) != 1
    ):
        raise ValueError("Checkpoint config does not describe the pinned one-label cross-encoder.")
    weight_path = model_dir / "model.safetensors"
    if weight_path.stat().st_size < 100_000_000:
        raise ValueError("Reranker weights are too small or incomplete.")
    with safe_open(str(weight_path), framework="pt", device="cpu") as weights:
        tensor_count = len(weights.keys())
    if tensor_count < 10:
        raise ValueError("Reranker safetensors contains too few tensors.")
    actual_sha256 = sha256_file(weight_path)
    if actual_sha256 != MODEL_SHA256:
        raise ValueError(
            "Pinned reranker checkpoint SHA-256 mismatch: "
            f"expected={MODEL_SHA256}, actual={actual_sha256}."
        )

    return {
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "checkpoint_sha256": actual_sha256,
        "checkpoint_bytes": weight_path.stat().st_size,
        "config_sha256": sha256_file(model_dir / "config.json"),
        "tokenizer_files_sha256": {
            filename: sha256_file(model_dir / filename)
            for filename in required if filename not in ("config.json", "model.safetensors")
        },
        "tensor_count": tensor_count,
        "architecture": config["architectures"][0],
        "num_labels": 1,
    }


def load_cross_encoder(model_dir: Path, max_length: int, torch_threads: int) -> Any:
    """Load pinned local checkpoint on CPU in float32 with Identity logits."""
    import torch
    from sentence_transformers import CrossEncoder

    if max_length <= 0 or max_length > 512 or torch_threads <= 0:
        raise ValueError("max_length must be 1..512 and torch_threads positive.")
    torch.set_num_threads(torch_threads)
    model = CrossEncoder(
        str(model_dir),
        device="cpu",
        max_length=max_length,
        activation_fn=torch.nn.Identity(),
        local_files_only=True,
        trust_remote_code=False,
    )
    model.eval()
    if str(model.dtype) != "torch.float32":
        raise ValueError(f"Expected CPU float32 model, got {model.dtype}.")
    return model
