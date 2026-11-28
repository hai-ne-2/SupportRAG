"""Xây Knowledge Base cục bộ từ PDF, TXT và Markdown."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

# Tokenizer phải được nạp từ checkpoint local, kể cả khi thư viện model có cache HF.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from support_rag.core.config import (  # noqa: E402
    DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256, OnlineSettings,
)
from support_rag.core.io import sha256_file  # noqa: E402
from support_rag.ingestion.chunking import ChunkingConfig, load_e5_tokenizer  # noqa: E402
from support_rag.ingestion.knowledge_base import build_knowledge_base  # noqa: E402
from support_rag.retrieval.dense import PASSAGE_PREFIX  # noqa: E402


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a local document Knowledge Base offline.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--kb-id", required=True)
    parser.add_argument("--output-root", type=Path, default=PROJECT_ROOT / "data/runtime/knowledge_bases")
    parser.add_argument("--chunk-size", type=int, default=256)
    parser.add_argument("--chunk-overlap", type=int, default=32)
    parser.add_argument("--max-file-bytes", type=int, default=20 * 1024 * 1024)
    parser.add_argument("--dense-model-dir", type=Path, default=OnlineSettings().dense_model_dir)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        tokenizer = load_e5_tokenizer(args.dense_model_dir)
        metadata = {
            "model_id": DENSE_MODEL_ID,
            "model_revision": DENSE_MODEL_REVISION,
            "model_safetensors_sha256": DENSE_MODEL_SHA256,
            "tokenizer_class": type(tokenizer).__name__,
            "tokenizer_json_sha256": sha256_file(args.dense_model_dir / "tokenizer.json"),
            "tokenizer_config_sha256": sha256_file(args.dense_model_dir / "tokenizer_config.json"),
            "sentence_bert_config_sha256": sha256_file(args.dense_model_dir / "sentence_bert_config.json"),
            "max_sequence_length": tokenizer.model_max_length,
            "prefix": PASSAGE_PREFIX,
        }
        manifest = build_knowledge_base(
            args.input_dir, args.kb_id, args.output_root, tokenizer, metadata,
            config=ChunkingConfig(args.chunk_size, args.chunk_overlap),
            max_file_bytes=args.max_file_bytes,
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Không thể xây Knowledge Base ({type(error).__name__}): {error}", file=sys.stderr)
        return 1
    print(
        f"Knowledge Base: {args.output_root / args.kb_id}\n"
        f"Documents: {manifest['counts']['documents']}\n"
        f"Chunks/corpus records: {manifest['counts']['chunks']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
