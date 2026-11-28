"""Tìm chunks trong một KB local, không gọi Gemini và không tự tạo embedding cache."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
from typing import Sequence

for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
    os.environ[name] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from support_rag.core.config import OnlineSettings  # noqa: E402
from support_rag.services.resources import load_knowledge_base_service  # noqa: E402
from support_rag.services.retrieval import KB_METHODS  # noqa: E402


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kb-id", required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--method", choices=KB_METHODS, default="hybrid")
    parser.add_argument("--top-k", type=int, choices=range(1, 11), default=5)
    parser.add_argument("--kb-root", type=Path, default=ROOT / "data/runtime/knowledge_bases")
    parser.add_argument("--cache-root", type=Path, default=ROOT / "data/runtime/cache/knowledge_bases")
    parser.add_argument("--model-dir", type=Path, default=OnlineSettings().dense_model_dir)
    parser.add_argument("--reranker-dir", type=Path, default=OnlineSettings().reranker_model_dir)
    parser.add_argument("--batch-size", type=int, default=8, help="Batch size đã dùng để tạo corpus cache.")
    parser.add_argument("--torch-threads", type=int, default=4)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if not args.query.strip():
            raise ValueError("Query phải có nội dung không rỗng.")
        service = load_knowledge_base_service(
            args.kb_id, method=args.method, kb_root=args.kb_root, cache_root=args.cache_root,
            model_dir=args.model_dir, reranker_dir=args.reranker_dir,
            batch_size=args.batch_size, torch_threads=args.torch_threads,
        )
        result = service.search(args.query, args.method, args.top_k)
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Không thể tìm kiếm KB ({type(error).__name__}): {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
