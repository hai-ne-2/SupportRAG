"""Chuẩn bị embeddings E5 local cho KB; cache hit không nạp model hoặc encode lại."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
    os.environ[name] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from support_rag.core.config import OnlineSettings  # noqa: E402
from support_rag.services.resources import prepare_knowledge_base_embeddings  # noqa: E402


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kb-id", required=True)
    parser.add_argument("--kb-root", type=Path, default=ROOT / "data/runtime/knowledge_bases")
    parser.add_argument("--cache-root", type=Path, default=ROOT / "data/runtime/cache/knowledge_bases")
    parser.add_argument("--model-dir", type=Path, default=OnlineSettings().dense_model_dir)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--torch-threads", type=int, default=4)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result = prepare_knowledge_base_embeddings(
            args.kb_id, kb_root=args.kb_root, cache_root=args.cache_root,
            model_dir=args.model_dir, batch_size=args.batch_size, torch_threads=args.torch_threads,
        )
        print(json.dumps({
            "kb_id": args.kb_id, "cache_hit": result.cache_hit,
            "vectors": len(result.entry.doc_ids), "dimension": result.entry.embeddings.shape[1],
            "cache_directory": str(result.entry.directory),
            "cache_bytes": sum(p.stat().st_size for p in result.entry.directory.iterdir() if p.is_file()),
            "timings_seconds": result.timings_seconds,
        }, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Không thể chuẩn bị KB embeddings ({type(error).__name__}): {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
