"""Chạy M7.2 trên fixture synthetic với Fake LLM; không gọi Gemini."""

from __future__ import annotations

import argparse
import importlib.metadata
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


# Đặt offline trước khi import bất kỳ thư viện model nào.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_DATASETS_OFFLINE"] = "1"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from support_rag.core.config import (  # noqa: E402
    DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256, OnlineSettings,
)
from support_rag.evaluation.answer.cases import (  # noqa: E402
    FIXTURE_SHA256, build_synthetic_corpus, load_cases,
)
from support_rag.evaluation.answer.runner import (  # noqa: E402
    FakeLLM, build_synthetic_retriever, run_evaluation, write_outputs,
)
from support_rag.retrieval.dense import (  # noqa: E402
    pooling_metadata, validate_local_checkpoint as validate_dense_checkpoint,
)
from support_rag.retrieval.reranker import (  # noqa: E402
    MODEL_ID as RERANKER_MODEL_ID,
    MODEL_REVISION as RERANKER_REVISION,
    MODEL_SHA256 as RERANKER_SHA256,
    load_cross_encoder,
    validate_local_checkpoint as validate_reranker_checkpoint,
)


FIXTURE_PATH = PROJECT_ROOT / "tests/fixtures/answer_eval_cases.jsonl"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data/experiments/results/answer_eval"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate synthetic answers using Fake LLM only.")
    parser.add_argument("setup", choices=("oracle", "retrieved-fast", "retrieved-quality"))
    parser.add_argument("--case-limit", type=int, default=None)
    parser.add_argument("--top-k", type=int, default=3, help="Retrieved Top-K; Oracle uses all case documents.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--llm", choices=("fake",), default="fake")
    parser.add_argument("--dry-run", action="store_true", help="Validate fixture and plan without model inference or writes.")
    parser.add_argument("--torch-threads", type=int, default=4)
    parser.add_argument("--dense-model-dir", type=Path, default=OnlineSettings().dense_model_dir)
    parser.add_argument("--reranker-model-dir", type=Path, default=OnlineSettings().reranker_model_dir)
    return parser.parse_args(argv)


def _safe_output_dir(path: Path, setup: str) -> Path:
    resolved = path.expanduser().resolve()
    data = PROJECT_ROOT / "data"
    for name in ("datasets", "runtime"):
        if resolved.is_relative_to(data / name):
            raise ValueError("Answer evaluation output cannot overwrite source data or model artifacts.")
    results = data / "experiments" / "results"
    if resolved.is_relative_to(results) and not resolved.is_relative_to(DEFAULT_OUTPUT_DIR):
        raise ValueError("Answer evaluation output must not overwrite other experiment results.")
    return resolved / setup


def _load_synthetic_retriever(args: argparse.Namespace, cases):
    """Nạp model local một lần; corpus synthetic được encode trong RAM."""
    import torch
    from sentence_transformers import SentenceTransformer

    if args.torch_threads <= 0:
        raise ValueError("torch_threads must be positive.")
    validate_dense_checkpoint(args.dense_model_dir, expected_sha256=DENSE_MODEL_SHA256)
    torch.set_num_threads(args.torch_threads)
    encoder = SentenceTransformer(
        str(args.dense_model_dir), device="cpu", trust_remote_code=False,
        local_files_only=True,
    )
    encoder.eval()
    if int(encoder.get_embedding_dimension()) != 384 or pooling_metadata(encoder)["enabled_modes"] != ["mean"]:
        raise ValueError("Dense checkpoint metadata does not match pinned E5 configuration.")
    reranker = None
    if args.setup == "retrieved-quality":
        validate_reranker_checkpoint(args.reranker_model_dir)
        reranker = load_cross_encoder(args.reranker_model_dir, max_length=512, torch_threads=args.torch_threads)
    return build_synthetic_retriever(cases, encoder, reranker)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.case_limit is not None and args.case_limit <= 0:
        raise ValueError("case_limit must be positive.")
    if not 1 <= args.top_k <= 10:
        raise ValueError("top_k must be in 1..10.")
    cases = load_cases(FIXTURE_PATH)
    corpus = build_synthetic_corpus(cases)
    selected_count = min(len(cases), args.case_limit or len(cases))
    destination = _safe_output_dir(args.output_dir, args.setup)
    if args.dry_run:
        print(f"dry-run: setup={args.setup}, cases={selected_count}, synthetic_documents={len(corpus)}, output={destination}")
        return 0

    started = time.perf_counter()
    retriever = _load_synthetic_retriever(args, cases) if args.setup != "oracle" else None
    rows, summary = run_evaluation(
        cases, args.setup, FakeLLM(), retriever, top_k=args.top_k,
        case_limit=args.case_limit,
    )
    metadata = {
        "fixture_sha256": FIXTURE_SHA256,
        "fixture_path": str(FIXTURE_PATH.relative_to(PROJECT_ROOT)),
        "setup": args.setup, "top_k": args.top_k if args.setup != "oracle" else None,
        "case_count": len(rows), "synthetic_document_count": len(corpus),
        "llm_kind": "fake", "llm_model_name": FakeLLM.model_name,
        "bm25": {"variant": "E1", "tokenizer": "lowercase Unicode punctuation",
                 "k1": 1.5, "b": 0.75, "epsilon": 0.25} if retriever is not None else None,
        "dense": {"model_id": DENSE_MODEL_ID, "revision": DENSE_MODEL_REVISION,
                  "checkpoint_sha256": DENSE_MODEL_SHA256, "corpus_prefix": "passage: ",
                  "query_prefix": "query: ", "batch_size": 8,
                  "corpus_cache": "in-memory synthetic only"} if retriever is not None else None,
        "reranker": {"model_id": RERANKER_MODEL_ID, "revision": RERANKER_REVISION,
                     "checkpoint_sha256": RERANKER_SHA256,
                     "batch_size": 8, "max_length": 512} if args.setup == "retrieved-quality" else None,
        "fusion": {"method": "RRF", "rrf_k": 60} if retriever is not None else None,
        "torch_threads": args.torch_threads if retriever is not None else None,
        "python_version": platform.python_version(),
        "dependency_versions": {
            name: importlib.metadata.version(name)
            for name in ("rank-bm25", "sentence-transformers", "torch", "numpy")
        },
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": time.perf_counter() - started,
        "interpretation": "Fake LLM pipeline diagnostics only; not Gemini answer quality.",
    }
    write_outputs(destination, rows, summary, metadata, cases)
    print(f"completed={summary['overall']['completed_cases']}/{len(rows)} setup={args.setup} output={destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
