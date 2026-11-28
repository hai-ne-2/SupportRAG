"""Chuẩn bị dữ liệu và metadata cố định cho các runner Meeting Full."""

from __future__ import annotations

import argparse
from pathlib import Path

from support_rag.core.config import DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256
from support_rag.core.io import sha256_file
from support_rag.evaluation.answer.meeting_dataset import load_meeting_cases, validate_meeting_cases
from support_rag.evaluation.answer.meeting_runner import FIXTURE_SHA256, PROMPT_PROFILE, TOP_K
from support_rag.ingestion.knowledge_base import load_knowledge_base
from support_rag.retrieval.embedding_cache import EmbeddingCache
from support_rag.retrieval.reranker import (
    MODEL_ID as RERANKER_MODEL_ID, MODEL_REVISION as RERANKER_REVISION,
    MODEL_SHA256 as RERANKER_SHA256, validate_local_checkpoint as validate_reranker_checkpoint,
)
from support_rag.services.resources import _kb_embedding_metadata, _local_e5_metadata


ROOT = Path(__file__).resolve().parents[3]


def _preflight_local(args: argparse.Namespace, kb) -> tuple[int, int]:
    """Chỉ đọc checkpoint và cache tương thích; tuyệt đối không encode corpus."""
    metadata = _local_e5_metadata(Path(args.model_dir).expanduser().resolve(), args.torch_threads)
    expected = _kb_embedding_metadata(kb, metadata, args.batch_size)
    entry = EmbeddingCache(Path(args.cache_root) / kb.kb_id).load(
        expected, [document.doc_id for document in kb.corpus],
    )
    if entry is None:
        raise FileNotFoundError("Embedding cache Meeting Full không có phiên bản tương thích.")
    if "reranker" in args.methods:
        validate_reranker_checkpoint(Path(args.reranker_dir).expanduser().resolve())
    return entry.embeddings.shape


def build_meeting_manifest(
    args: argparse.Namespace, digest: str, kind: str, model_name: str, timeout_seconds: int | None,
) -> dict:
    """Giữ nguyên metadata cấu hình đã dùng cho run M8."""
    return {
        "kb_id": "meeting_full", "fixture_sha256": digest,
        "kb_manifest_sha256": sha256_file(Path(args.kb_root) / "meeting_full/manifest.json"),
        "methods": args.methods, "top_k": TOP_K, "llm_kind": kind,
        "model_name": model_name, "generation": {"temperature": 0, "max_output_tokens": 512,
                                                   "max_attempts": 1, "timeout_seconds": timeout_seconds},
        "prompt_profile": PROMPT_PROFILE,
        "bm25": {"variant": "E1", "tokenizer": "unicode_punctuation_tokenize",
                 "k1": 1.5, "b": 0.75, "epsilon": 0.25},
        "dense": {"model_id": DENSE_MODEL_ID, "revision": DENSE_MODEL_REVISION,
                  "checkpoint_sha256": DENSE_MODEL_SHA256},
        "reranker": {"model_id": RERANKER_MODEL_ID, "revision": RERANKER_REVISION,
                     "checkpoint_sha256": RERANKER_SHA256},
        "rrf_k": 60, "candidate_depth_each": 10,
        "batch_size": args.batch_size, "torch_threads": args.torch_threads,
    }


def load_validated_meeting_inputs(args: argparse.Namespace):
    """Đọc fixture/KB đã đóng băng, không nạp model hoặc ghi artifact."""
    kb = load_knowledge_base("meeting_full", args.kb_root)
    cases_path = ROOT / "data/datasets/meeting_full/evaluation/cases.jsonl"
    cases, digest = load_meeting_cases(cases_path)
    if digest != FIXTURE_SHA256 or len(kb.documents) != 30 or len(kb.chunks) != 228:
        raise ValueError("Fixture/KB không khớp phiên bản Meeting Full đã cố định.")
    documents_dir = ROOT / "data/datasets/meeting_full/documents"
    for document in kb.documents:
        if sha256_file(documents_dir / document["source_path"]) != document["sha256"]:
            raise ValueError("Transcript khác KB manifest.")
    validate_meeting_cases(cases, kb.chunks, documents_dir)
    return kb, cases, digest
