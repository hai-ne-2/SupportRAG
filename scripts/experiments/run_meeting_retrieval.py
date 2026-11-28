"""Đánh giá Retrieval Meeting Full bằng KB service offline và nhãn M8.4b."""

from __future__ import annotations

import argparse
import importlib.metadata
import os
import platform
import sys
import time
from pathlib import Path
from typing import Sequence

for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
    os.environ[name] = "1"
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from support_rag.core.config import (  # noqa: E402
    DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256, OnlineSettings,
)
from support_rag.core.io import sha256_file, write_json_atomic, write_jsonl_atomic  # noqa: E402
from support_rag.evaluation.answer.meeting_dataset import (  # noqa: E402
    load_meeting_cases, validate_meeting_cases,
)
from support_rag.evaluation.retrieval.meeting_benchmark import run_meeting_retrieval  # noqa: E402
from support_rag.ingestion.knowledge_base import load_knowledge_base  # noqa: E402
from support_rag.retrieval.reranker import (  # noqa: E402
    MODEL_ID as RERANKER_MODEL_ID, MODEL_REVISION as RERANKER_MODEL_REVISION,
    MODEL_SHA256 as RERANKER_MODEL_SHA256,
)
from support_rag.services.resources import load_knowledge_base_service  # noqa: E402


EXPECTED_CASES_SHA256 = "6e98f2919f09477897059e5801e49f20ca91a261f2f9e487db9275deaa55f2b6"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "data/datasets/meeting_full/evaluation/cases.jsonl")
    parser.add_argument("--documents-dir", type=Path, default=ROOT / "data/datasets/meeting_full/documents")
    parser.add_argument("--kb-root", type=Path, default=ROOT / "data/runtime/knowledge_bases")
    parser.add_argument("--cache-root", type=Path, default=ROOT / "data/runtime/cache/knowledge_bases")
    parser.add_argument("--model-dir", type=Path, default=OnlineSettings().dense_model_dir)
    parser.add_argument("--reranker-dir", type=Path, default=OnlineSettings().reranker_model_dir)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/experiments/results/meeting_full_retrieval")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--torch-threads", type=int, default=4)
    parser.add_argument("--validate-only", action="store_true", help="Kiểm tra fixture và KB, không load model.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    started = time.perf_counter()
    try:
        kb = load_knowledge_base("meeting_full", args.kb_root)
        if len(kb.documents) != 30 or len(kb.chunks) != 228:
            raise ValueError("Meeting Full không còn đúng 30 documents/228 chunks.")
        for document in kb.documents:
            source = args.documents_dir / document["source_path"]
            if sha256_file(source) != document["sha256"]:
                raise ValueError(f"Transcript không khớp KB: {document['source_path']}")
        cases, fixture_sha256 = load_meeting_cases(args.cases)
        if fixture_sha256 != EXPECTED_CASES_SHA256:
            raise ValueError("SHA-256 evaluation fixture không khớp protocol M8.4b.")
        validate_meeting_cases(cases, kb.chunks, args.documents_dir)
        validation_seconds = time.perf_counter() - started
        if args.validate_only:
            print(f"Cấu trúc và quote hợp lệ: {len(cases)} cases; KB: {len(kb.chunks)} chunks; SHA-256: {fixture_sha256}")
            return 0
        loaded_at = time.perf_counter()
        service = load_knowledge_base_service(
            "meeting_full", method="reranker", kb_root=args.kb_root,
            cache_root=args.cache_root, model_dir=args.model_dir,
            reranker_dir=args.reranker_dir, batch_size=args.batch_size,
            torch_threads=args.torch_threads,
        )
        service_load_seconds = time.perf_counter() - loaded_at
        searched_at = time.perf_counter()
        metrics, details = run_meeting_retrieval(cases, service, set(service.corpus))
        search_seconds = time.perf_counter() - searched_at
        metadata = {
            "kb_id": "meeting_full", "documents": len(kb.documents), "chunks": len(kb.chunks),
            "answerable_queries": sum(case["answerable"] for case in cases),
            "unanswerable_excluded": sum(not case["answerable"] for case in cases),
            "fixture_sha256": fixture_sha256,
            "kb_manifest_sha256": sha256_file(args.kb_root / "meeting_full/manifest.json"),
            "top_k": 5, "candidate_depth_each": 10, "rrf_k": 60,
            "bm25": {"algorithm": "BM25Okapi", "k1": service.bm25.k1,
                     "b": service.bm25.b, "epsilon": service.bm25.epsilon,
                     "tokenizer": "unicode_punctuation_tokenize"},
            "dense": {"model_id": DENSE_MODEL_ID, "revision": DENSE_MODEL_REVISION,
                      "checkpoint_sha256": DENSE_MODEL_SHA256,
                      "query_prefix": "query: ", "corpus_cache_reused": True},
            "reranker": {"model_id": RERANKER_MODEL_ID, "revision": RERANKER_MODEL_REVISION,
                         "checkpoint_sha256": RERANKER_MODEL_SHA256,
                         "candidate_union_max": 20, "batch_size": 8, "max_length": 512},
            "environment": {"device": "cpu", "torch_threads": args.torch_threads,
                            "python": platform.python_version(),
                            "versions": {name: importlib.metadata.version(name) for name in
                                         ("torch", "sentence-transformers", "rank-bm25", "numpy")}},
            "timings_seconds": {"validation": validation_seconds,
                                "service_load": service_load_seconds, "search": search_seconds,
                                "total": time.perf_counter() - started},
            "latency_method": "Sequential service.search() total_time_ms after one CPU service load; first search may include inference warm-up, no generation",
        }
        write_json_atomic(args.output_dir / "metrics.json", metrics)
        write_jsonl_atomic(args.output_dir / "per_query.jsonl", details)
        write_json_atomic(args.output_dir / "metadata.json", metadata)
        for method, values in metrics.items():
            overall = values["overall"]
            print(f"{method}: R@5={overall['Recall@5']:.4f}, MRR@5={overall['MRR@5']:.4f}, nDCG@5={overall['nDCG@5']:.4f}")
        print(f"Kết quả: {args.output_dir}")
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Meeting Full retrieval evaluation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
