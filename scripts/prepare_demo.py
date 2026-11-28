"""Chuẩn bị checkpoint và KB mẫu meeting_full cho bản clone mới."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from support_rag.core.config import (  # noqa: E402
    DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256,
)
from support_rag.core.io import sha256_file  # noqa: E402
from support_rag.ingestion.document_loader import load_documents  # noqa: E402
from support_rag.ingestion.knowledge_base import KnowledgeBase, load_knowledge_base  # noqa: E402
from support_rag.retrieval.dense import (  # noqa: E402
    PASSAGE_PREFIX, validate_local_checkpoint as validate_e5_checkpoint,
)
from support_rag.retrieval.embedding_cache import EmbeddingCache, EmbeddingCacheEntry  # noqa: E402
from support_rag.retrieval.reranker import (  # noqa: E402
    MODEL_ID as RERANKER_MODEL_ID, MODEL_REVISION as RERANKER_REVISION,
    validate_local_checkpoint as validate_reranker_checkpoint,
)
from support_rag.services.resources import _kb_embedding_metadata, _local_e5_metadata  # noqa: E402


KB_ID = "meeting_full"
BATCH_SIZE = 8
TORCH_THREADS = 4
E5_FILES = (
    "model.safetensors", "config.json", "modules.json", "sentence_bert_config.json",
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
    "sentencepiece.bpe.model", "1_Pooling/config.json",
)
RERANKER_FILES = (
    "config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json",
    "special_tokens_map.json", "sentencepiece.bpe.model",
)


def _ensure_checkpoint(
    repo_id: str, revision: str, target: Path, required_files: tuple[str, ...],
    validate: Callable[[Path], object], *, offline: bool,
) -> str:
    """Chỉ publish snapshot đã kiểm chứng; checkpoint cũ không bị ghi đè."""
    if target.exists():
        if not target.is_dir() or target.is_symlink():
            raise ValueError(f"Checkpoint đích không phải thư mục an toàn: {target}")
        validate(target)
        return "reused"
    if offline or os.environ.get("HF_HUB_OFFLINE") == "1":
        raise FileNotFoundError(f"Thiếu checkpoint {repo_id}; cần tải trước khi chạy offline.")

    from huggingface_hub import snapshot_download

    target.parent.mkdir(parents=True, exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=f".{target.name}-download-", dir=target.parent))
    try:
        try:
            snapshot_download(
                repo_id=repo_id, revision=revision, local_dir=staged,
                allow_patterns=list(required_files), max_workers=4,
            )
        except Exception as error:
            raise RuntimeError(
                f"Không tải được checkpoint {repo_id} ({type(error).__name__})."
            ) from None
        validate(staged)
        if target.exists():
            raise FileExistsError(f"Checkpoint đích đã xuất hiện trong lúc tải: {target}")
        os.replace(staged, target)
    finally:
        if staged.exists():
            shutil.rmtree(staged)
    return "downloaded"


def _run_cli(root: Path, script: str, *args: str) -> None:
    """Dùng CLI đã kiểm chứng; không tạo thêm đường build hoặc encode riêng."""
    environment = os.environ.copy()
    environment.update({name: "1" for name in (
        "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE",
    )})
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / script), *args],
        cwd=root, env=environment, text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise RuntimeError(f"{script} thất bại: {result.stderr.strip()[-500:]}")
    if result.stdout.strip():
        print(result.stdout.strip())


def _verify_kb(root: Path, e5_dir: Path) -> KnowledgeBase:
    """Bản KB có sẵn phải đúng corpus synthetic và tokenizer hiện tại."""
    kb = load_knowledge_base(KB_ID, root / "data/runtime/knowledge_bases")
    documents = load_documents(root / "data/datasets/meeting_full/documents")
    expected = [(document.relative_path, document.sha256) for document in documents]
    actual = [(record["source_path"], record["sha256"]) for record in kb.documents]
    if actual != expected:
        raise ValueError("KB meeting_full không khớp tài liệu synthetic trong repository.")
    chunking = kb.manifest["chunking"]
    if (chunking.get("chunk_size"), chunking.get("chunk_overlap")) != (256, 32):
        raise ValueError("KB meeting_full không dùng cấu hình chunking demo.")
    tokenizer = kb.manifest["tokenizer"]
    expected_tokenizer = {
        "model_id": DENSE_MODEL_ID,
        "model_revision": DENSE_MODEL_REVISION,
        "model_safetensors_sha256": DENSE_MODEL_SHA256,
        "prefix": PASSAGE_PREFIX,
        "tokenizer_json_sha256": sha256_file(e5_dir / "tokenizer.json"),
        "tokenizer_config_sha256": sha256_file(e5_dir / "tokenizer_config.json"),
        "sentence_bert_config_sha256": sha256_file(e5_dir / "sentence_bert_config.json"),
    }
    if any(tokenizer.get(name) != value for name, value in expected_tokenizer.items()):
        raise ValueError("KB meeting_full không khớp checkpoint/tokenizer E5.")
    return kb


def _load_cache(root: Path, e5_dir: Path, kb: KnowledgeBase) -> EmbeddingCacheEntry | None:
    metadata = _local_e5_metadata(e5_dir, TORCH_THREADS)
    expected = _kb_embedding_metadata(kb, metadata, BATCH_SIZE)
    return EmbeddingCache(root / "data/runtime/cache/knowledge_bases" / KB_ID).load(
        expected, [document.doc_id for document in kb.corpus],
    )


def prepare_demo(root: Path, *, offline: bool = False, check_only: bool = False) -> dict[str, object]:
    """Chuẩn bị từng bước và dừng nếu artifact hiện có không tương thích."""
    root = root.resolve()
    input_dir = root / "data/datasets/meeting_full/documents"
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Thiếu dataset synthetic: {input_dir}")
    e5_dir = root / "data/runtime/models/multilingual-e5-small"
    reranker_dir = root / "data/runtime/models/reranker"
    e5_status = _ensure_checkpoint(
        DENSE_MODEL_ID, DENSE_MODEL_REVISION, e5_dir, E5_FILES,
        lambda path: validate_e5_checkpoint(path, expected_sha256=DENSE_MODEL_SHA256),
        offline=offline or check_only,
    )
    reranker_status = _ensure_checkpoint(
        RERANKER_MODEL_ID, RERANKER_REVISION, reranker_dir, RERANKER_FILES,
        validate_reranker_checkpoint, offline=offline or check_only,
    )

    kb_dir = root / "data/runtime/knowledge_bases" / KB_ID
    if not kb_dir.exists():
        if check_only:
            raise FileNotFoundError(f"Thiếu KB mẫu: {kb_dir}")
        _run_cli(root, "build_knowledge_base.py", "--input-dir", str(input_dir), "--kb-id", KB_ID)
    kb = _verify_kb(root, e5_dir)

    entry = _load_cache(root, e5_dir, kb)
    cache_status = "reused"
    if entry is None:
        if check_only:
            raise FileNotFoundError("Thiếu embedding cache meeting_full tương thích.")
        _run_cli(root, "encode_knowledge_base.py", "--kb-id", KB_ID,
                 "--batch-size", str(BATCH_SIZE), "--torch-threads", str(TORCH_THREADS))
        entry = _load_cache(root, e5_dir, kb)
        cache_status = "created"
    if entry is None:
        raise RuntimeError("Embedding cache meeting_full vẫn thiếu sau khi encode.")
    return {
        "e5": e5_status, "reranker": reranker_status,
        "documents": len(kb.documents), "chunks": len(kb.chunks),
        "embedding_shape": list(entry.embeddings.shape), "cache": cache_status,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Chỉ dùng checkpoint local; vẫn tạo KB/cache nếu thiếu.")
    parser.add_argument("--check-only", action="store_true", help="Chỉ kiểm chứng; không tải hoặc tạo artifact.")
    args = parser.parse_args(argv)
    try:
        result = prepare_demo(PROJECT_ROOT, offline=args.offline, check_only=args.check_only)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Chuẩn bị demo thất bại: {error}", file=sys.stderr)
        return 1
    print("meeting_full sẵn sàng cho Docker:", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
