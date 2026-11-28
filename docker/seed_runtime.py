"""Sao chép KB mẫu đã kiểm chứng vào Docker volume trước khi Backend khởi động."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from support_rag.core.config import OnlineSettings
from support_rag.core.io import sha256_file
from support_rag.ingestion.knowledge_base import load_knowledge_base
from support_rag.retrieval.embedding_cache import EmbeddingCache
from support_rag.services.resources import _kb_embedding_metadata, _local_e5_metadata


KB_ID = "meeting_full"
SOURCE_ROOT = Path("/seed-source")
TARGET_ROOT = Path("/seed-target")


def _validate(root: Path, model_metadata: dict, expected_manifest: str | None = None) -> tuple[str, list[str]]:
    """Dùng cùng kiểm tra artifact/cache với Retrieval; không encode lại corpus."""
    kb = load_knowledge_base(KB_ID, root / "knowledge_bases")
    manifest = sha256_file(root / "knowledge_bases" / KB_ID / "manifest.json")
    if expected_manifest is not None and manifest != expected_manifest:
        raise ValueError("KB mẫu trong Docker không khớp manifest nguồn.")
    doc_ids = [document.doc_id for document in kb.corpus]
    metadata = _kb_embedding_metadata(kb, model_metadata, batch_size=8)
    cache = EmbeddingCache(root / "cache" / "knowledge_bases" / KB_ID)
    if cache.load(metadata, doc_ids) is None:
        raise FileNotFoundError("Embedding cache của meeting_full chưa sẵn sàng.")
    return manifest, doc_ids


def _set_owner(root: Path) -> None:
    """Backend chạy bằng UID/GID host nên volume mới cần có quyền ghi tương ứng."""
    uid = int(os.environ.get("SUPPORTRAG_DOCKER_UID", "1000"))
    gid = int(os.environ.get("SUPPORTRAG_DOCKER_GID", "1000"))
    for path in (root, *root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Docker runtime không được chứa symlink.")
        stat = path.stat()
        if (stat.st_uid, stat.st_gid) != (uid, gid):
            os.chown(path, uid, gid)


def seed_meeting_full(source: Path = SOURCE_ROOT, target: Path = TARGET_ROOT) -> None:
    """Chỉ công bố bản copy hợp lệ; giữ nguyên mọi KB managed trong volume."""
    model_metadata = _local_e5_metadata(OnlineSettings().dense_model_dir, torch_threads=4)
    source_manifest, doc_ids = _validate(source, model_metadata)
    target.mkdir(parents=True, exist_ok=True)
    target_kb = target / "knowledge_bases" / KB_ID
    target_cache = target / "cache" / "knowledge_bases" / KB_ID

    if target_kb.exists() or target_cache.exists():
        # Không ghi đè artifact hiện có khi một lần seed trước bị gián đoạn.
        if target_kb.exists():
            kb = load_knowledge_base(KB_ID, target / "knowledge_bases")
            if sha256_file(target_kb / "manifest.json") != source_manifest:
                raise ValueError("KB mẫu Docker đã tồn tại với nội dung khác nguồn.")
            if [document.doc_id for document in kb.corpus] != doc_ids:
                raise ValueError("Thứ tự chunks của KB mẫu Docker đã thay đổi.")
        if target_cache.exists():
            source_kb = load_knowledge_base(KB_ID, source / "knowledge_bases")
            metadata = _kb_embedding_metadata(source_kb, model_metadata, batch_size=8)
            if EmbeddingCache(target_cache).load(metadata, doc_ids) is None:
                raise ValueError("Embedding cache Docker đã tồn tại nhưng không tương thích.")

    with tempfile.TemporaryDirectory(prefix=".seed-meeting-full-", dir=target) as temporary:
        staged = Path(temporary)
        for relative in (Path("knowledge_bases") / KB_ID, Path("cache/knowledge_bases") / KB_ID):
            destination = staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source / relative, destination)
        _validate(staged, model_metadata, source_manifest)
        for relative, destination in (
            (Path("knowledge_bases") / KB_ID, target_kb),
            (Path("cache/knowledge_bases") / KB_ID, target_cache),
        ):
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged / relative, destination)

    _validate(target, model_metadata, source_manifest)
    _set_owner(target)
    print("meeting_full artifacts và embedding cache trong Docker volume: hợp lệ")


if __name__ == "__main__":
    seed_meeting_full()
