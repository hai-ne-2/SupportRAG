"""Vòng đời KB local: nhận tài liệu, build bằng pipeline hiện có, rồi công bố."""

from __future__ import annotations

import os
import re
import tempfile
import threading
import json
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from support_rag.core.config import (
    DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256, OnlineSettings, ROOT,
    load_project_env,
)
from support_rag.core.io import sha256_file
from support_rag.ingestion.chunking import ChunkingConfig, load_e5_tokenizer
from support_rag.ingestion.document_loader import DEFAULT_MAX_FILE_BYTES, DocumentLoadError, load_documents
from support_rag.ingestion.knowledge_base import KB_ID_PATTERN, build_knowledge_base, load_knowledge_base
from support_rag.retrieval.dense import PASSAGE_PREFIX
from support_rag.services.resources import KnowledgeBaseServiceManager, prepare_knowledge_base_embeddings
from support_rag.storage.db import make_engine
from support_rag.storage.kb_repository import KBRepository, document_record
from support_rag.storage.models import KnowledgeBaseRecord


MAX_FILES_PER_REQUEST = 10
MAX_FILES_PER_KB = 30
MAX_TOTAL_BYTES = 100 * 1024 * 1024
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(?:pdf|txt|md)\Z", re.IGNORECASE)


class KBConflictError(ValueError):
    """ID/file đã có, hoặc KB không ở trạng thái cho phép thao tác."""


class KBNotReadyError(ValueError):
    """KB đã tạo nhưng chưa build xong."""


class KBMissingError(FileNotFoundError):
    """KB không tồn tại trong root được quản lý."""


class KnowledgeBaseManagementService:
    """Lưu uploads riêng; không cho client chọn đường dẫn filesystem."""

    def __init__(
        self, kb_root: Path, upload_root: Path,
        cache_root: Path = ROOT / "data/runtime/cache/knowledge_bases",
        *, repository: KBRepository,
        retrieval_manager: KnowledgeBaseServiceManager | None = None,
    ) -> None:
        self.kb_root = Path(kb_root)
        self.upload_root = Path(upload_root)
        self.cache_root = Path(cache_root)
        self.repository = repository
        self.retrieval_manager = retrieval_manager
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def _lock(self, kb_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(kb_id, threading.Lock())

    def _paths(self, kb_id: str) -> tuple[Path, Path, Path]:
        if not isinstance(kb_id, str) or KB_ID_PATTERN.fullmatch(kb_id) is None:
            raise ValueError("kb_id không hợp lệ.")
        base = self.upload_root / kb_id
        if any(path.is_symlink() for path in (self.upload_root, base, base / "documents", base / "state.json")):
            raise ValueError("Symlink không được dùng cho KB upload.")
        return base, base / "documents", base / "state.json"

    def _state(self, kb_id: str) -> dict:
        self._paths(kb_id)
        record = self.repository.get(kb_id)
        if record is None:
            raise KBMissingError(kb_id)
        return {"kb_id": record.kb_id, "status": record.status, "error": record.error_code}

    def _write_state(self, kb_id: str, status: str, error: str | None = None) -> None:
        old = ("UPLOADED", "FAILED") if status == "BUILDING" else ("BUILDING",)
        if not self.repository.transition(kb_id, old, status, error_code=error):
            raise KBConflictError("Trạng thái KB đã thay đổi; thao tác bị từ chối.")

    def _documents(self, directory: Path) -> list[dict]:
        if not directory.is_dir():
            return []
        result = []
        for path in sorted(directory.iterdir(), key=lambda p: p.name):
            if path.is_symlink() or not path.is_file():
                raise ValueError("Upload chứa file không hợp lệ.")
            result.append({"name": path.name, "size_bytes": path.stat().st_size})
        return result

    def _verify_ready(self, kb_id: str, record: KnowledgeBaseRecord) -> None:
        """READY chỉ hợp lệ khi artifact, nguồn và E5 cache còn dùng được."""
        kb = load_knowledge_base(kb_id, self.kb_root)
        digest = sha256_file(self.kb_root / kb_id / "manifest.json")
        if record.manifest_sha256 is not None and record.manifest_sha256 != digest:
            raise ValueError("Manifest KB đã thay đổi so với PostgreSQL.")
        by_path = {item.relative_path: item for item in record.documents}
        if set(by_path) != {item["source_path"] for item in kb.documents}:
            raise ValueError("Documents trong PostgreSQL và artifact không khớp.")
        for item in kb.documents:
            saved = by_path[item["source_path"]]
            if saved.sha256 != item["sha256"] or saved.size_bytes != item["size_bytes"] or (
                saved.artifact_document_id is not None and saved.artifact_document_id != item["document_id"]
            ):
                raise ValueError("Document metadata không khớp artifact.")
        if record.kind == "managed":
            _, documents, _ = self._paths(kb_id)
            for item in record.documents:
                source = documents / item.relative_path
                if not source.is_file() or source.is_symlink() or sha256_file(source) != item.sha256:
                    raise FileNotFoundError("File upload không còn khớp PostgreSQL.")
        cache = self.cache_root / kb_id
        if not cache.is_dir() or not any(
            (entry / "embeddings.npy").is_file() and (entry / "metadata.json").is_file()
            and (entry / "doc_ids.json").is_file() for entry in cache.iterdir() if entry.is_dir()
        ):
            raise FileNotFoundError("Embedding cache của KB không tồn tại.")
        if self.retrieval_manager is not None:
            self.retrieval_manager.prepare(kb_id, "dense")

    def reconcile_startup(self) -> dict[str, int]:
        """Nhập state.json cũ một lần; sau đó PostgreSQL luôn quyết định trạng thái."""
        counts = {"imported": 0, "registered_prebuilt": 0, "recovered": 0, "failed": 0}
        if self.upload_root.is_dir():
            for base in sorted(self.upload_root.iterdir()):
                if not base.is_dir() or base.is_symlink() or not KB_ID_PATTERN.fullmatch(base.name):
                    continue
                state_path = base / "state.json"
                if not state_path.is_file() or state_path.is_symlink() or self.repository.get(base.name):
                    continue
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if state.get("kb_id") != base.name or state.get("status") not in (
                    "CREATED", "UPLOADED", "BUILDING", "READY", "FAILED"
                ):
                    raise ValueError("state.json cũ không hợp lệ; không tự nhập metadata.")
                documents = base / "documents"
                rows = load_documents(documents) if self._documents(documents) else []
                record = KnowledgeBaseRecord(kb_id=base.name, kind="managed",
                                             status=state["status"], error_code=state.get("error"))
                record.documents = [document_record(base.name, name=row.relative_path,
                                                     size_bytes=row.size_bytes, sha256=row.sha256)
                                    for row in rows]
                try:
                    self.repository.create(record)
                    counts["imported"] += 1
                except IntegrityError:
                    pass  # Worker khác đã nhập; khóa duy nhất trong DB ngăn nhân bản.
        if (self.kb_root / "meeting_full").is_dir() and self.repository.get("meeting_full") is None:
            kb = load_knowledge_base("meeting_full", self.kb_root)
            record = KnowledgeBaseRecord(kb_id="meeting_full", kind="prebuilt", status="READY",
                                         manifest_sha256=sha256_file(self.kb_root / "meeting_full/manifest.json"))
            record.documents = [document_record("meeting_full", name=row["source_path"],
                                                size_bytes=row["size_bytes"], sha256=row["sha256"],
                                                artifact_document_id=row["document_id"])
                                for row in kb.documents]
            self._verify_ready("meeting_full", record)
            try:
                self.repository.create(record)
                counts["registered_prebuilt"] += 1
            except IntegrityError:
                pass
        for record in self.repository.list():
            if record.status in ("READY", "BUILDING"):
                try:
                    self._verify_ready(record.kb_id, record)
                except (ValueError, FileNotFoundError, OSError, RuntimeError) as error:
                    if self.repository.transition(record.kb_id, (record.status,), "FAILED",
                                                  error_code=f"Reconcile{type(error).__name__}"):
                        counts["failed"] += 1
                else:
                    if record.status == "BUILDING":
                        kb = load_knowledge_base(record.kb_id, self.kb_root)
                        by_path = {row["source_path"]: row["document_id"] for row in kb.documents}
                        with self.repository.lock(record.kb_id) as (_, current):
                            if current is not None and current.status == "BUILDING":
                                for item in current.documents:
                                    item.artifact_document_id = by_path[item.relative_path]
                                current.manifest_sha256 = sha256_file(
                                    self.kb_root / record.kb_id / "manifest.json"
                                )
                                current.status = "READY"
                                current.error_code = None
                                counts["recovered"] += 1
            elif record.kind == "managed" and record.status in ("CREATED", "UPLOADED", "FAILED"):
                _, documents, _ = self._paths(record.kb_id)
                disk = {row["name"] for row in self._documents(documents)}
                expected = {item.relative_path for item in record.documents}
                # Crash giữa publish file và commit DB: giữ bản mồ côi ngoài documents để có thể upload lại.
                for name in sorted(disk - expected):
                    quarantine = self.upload_root / record.kb_id / ".orphaned"
                    if quarantine.is_symlink():
                        raise ValueError("Thư mục quarantine không được là symlink.")
                    quarantine.mkdir(exist_ok=True)
                    os.replace(documents / name, quarantine / f"{uuid4().hex}-{name}")
                if not documents.is_dir() or disk != expected or any(
                    not (documents / item.relative_path).is_file()
                    or sha256_file(documents / item.relative_path) != item.sha256
                    for item in record.documents
                ):
                    self.repository.transition(record.kb_id, (record.status,), "FAILED",
                                               error_code="UploadMetadataMismatch")
        return counts

    def close(self) -> None:
        self.repository.close()

    def create(self, kb_id: str) -> dict:
        if kb_id == "meeting_full":
            raise KBConflictError("meeting_full là KB demo chỉ đọc.")
        base, documents, _ = self._paths(kb_id)
        with self._lock(kb_id):
            artifact = self.kb_root / kb_id
            if self.repository.get(kb_id) is not None or base.exists() or artifact.exists() or artifact.is_symlink():
                raise KBConflictError("kb_id đã tồn tại.")
            self.upload_root.mkdir(parents=True, exist_ok=True)
            base.mkdir()
            try:
                documents.mkdir()
                self.repository.create(KnowledgeBaseRecord(kb_id=kb_id, kind="managed", status="CREATED"))
            except IntegrityError as error:
                documents.rmdir()
                base.rmdir()
                raise KBConflictError("kb_id đã tồn tại.") from error
            except Exception:
                if documents.is_dir():
                    documents.rmdir()
                base.rmdir()
                raise
        return self.get(kb_id)

    def get(self, kb_id: str) -> dict:
        self._paths(kb_id)
        record = self.repository.get(kb_id)
        if record is None:
            raise KBMissingError(kb_id)
        return {"kb_id": kb_id, "status": record.status, "error": record.error_code,
                "managed": record.kind == "managed",
                "documents": [{"name": item.relative_path, "size_bytes": item.size_bytes}
                              for item in sorted(record.documents, key=lambda row: row.relative_path)]}

    def list(self) -> list[dict]:
        return [self.get(record.kb_id) for record in self.repository.list()]

    def require_ready(self, kb_id: str) -> None:
        record = self.repository.get(kb_id)
        if record is None:
            raise KBMissingError(kb_id)
        if record.status != "READY":
            raise KBNotReadyError("KB chưa sẵn sàng; hãy upload và build trước khi search/answer.")
        try:
            self._verify_ready(kb_id, record)
        except (ValueError, FileNotFoundError, OSError, RuntimeError):
            self.repository.transition(kb_id, ("READY",), "FAILED", error_code="MissingArtifactOrCache")
            raise KBNotReadyError("KB artifact hoặc embedding cache không còn hợp lệ.") from None

    def upload(self, kb_id: str, files: list[tuple[str, BinaryIO]]) -> dict:
        if not 1 <= len(files) <= MAX_FILES_PER_REQUEST:
            raise ValueError(f"Mỗi request cần 1..{MAX_FILES_PER_REQUEST} file.")
        _, documents, _ = self._paths(kb_id)
        lock = self._lock(kb_id)
        if not lock.acquire(blocking=False):
            raise KBConflictError("KB đang được thay đổi hoặc build.")
        moved: list[Path] = []
        try:
            with self.repository.lock(kb_id) as (session, record):
                if record is None:
                    raise KBMissingError(kb_id)
                if record.kind != "managed" or record.status not in ("CREATED", "UPLOADED", "FAILED"):
                    raise KBConflictError("Chỉ upload trước khi KB ở trạng thái READY.")
                names = [name for name, _ in files]
                if any(not SAFE_NAME.fullmatch(name) or name in (".", "..") for name in names):
                    raise ValueError("Tên file phải là tên ASCII an toàn, đuôi PDF/TXT/MD.")
                if len(set(names)) != len(names):
                    raise KBConflictError("Request có tên file trùng.")
                existing = {item.relative_path: item.size_bytes for item in record.documents}
                if len(existing) + len(files) > MAX_FILES_PER_KB:
                    raise ValueError(f"Mỗi KB tối đa {MAX_FILES_PER_KB} file.")
                if any(name in existing or (documents / name).exists() for name in names):
                    raise KBConflictError("File đã tồn tại; không ghi đè upload.")
                if {item["name"] for item in self._documents(documents)} != set(existing):
                    raise KBConflictError("File upload và metadata không khớp; cần reconciliation.")
                total = sum(existing.values())
                with tempfile.TemporaryDirectory(prefix=".upload-", dir=self.upload_root) as temporary:
                    staging = Path(temporary)
                    for name, source in files:
                        remaining = min(DEFAULT_MAX_FILE_BYTES, MAX_TOTAL_BYTES - total)
                        data = source.read(remaining + 1)
                        if len(data) > remaining:
                            raise ValueError("File hoặc tổng KB vượt giới hạn dung lượng.")
                        total += len(data)
                        (staging / name).write_bytes(data)
                    load_documents(staging, max_file_bytes=DEFAULT_MAX_FILE_BYTES)
                    for name in names:
                        target = documents / name
                        os.replace(staging / name, target)
                        moved.append(target)
                        session.add(document_record(kb_id, name=name, size_bytes=target.stat().st_size,
                                                    sha256=sha256_file(target)))
                    record.status = "UPLOADED"
                    record.error_code = None
        except Exception:
            # PostgreSQL không rollback filesystem; bù các file vừa publish nếu commit thất bại.
            for path in moved:
                path.unlink(missing_ok=True)
            raise
        finally:
            lock.release()
        return self.get(kb_id)

    def build(self, kb_id: str) -> dict:
        _, documents, _ = self._paths(kb_id)
        lock = self._lock(kb_id)
        if not lock.acquire(blocking=False):
            raise KBConflictError("KB đang được build hoặc thay đổi.")
        try:
            state = self._state(kb_id)
            record = self.repository.get(kb_id)
            if record is None:
                raise KBMissingError(kb_id)
            if record.kind != "managed":
                raise KBConflictError("KB prebuilt chỉ đọc.")
            if state["status"] not in ("UPLOADED", "FAILED"):
                raise KBConflictError("KB cần tài liệu đã upload trước khi build.")
            artifact = self.kb_root / kb_id
            if artifact.exists() or artifact.is_symlink():
                raise KBConflictError("KB artifact đã tồn tại; không ghi đè.")
            if not record.documents or {row["name"] for row in self._documents(documents)} != {
                item.relative_path for item in record.documents
            }:
                raise ValueError("KB chưa có tài liệu hoặc metadata không khớp.")
            self._write_state(kb_id, "BUILDING")
            try:
                # Dùng lại đúng tokenizer, metadata và builder của CLI sản phẩm.
                model_dir = OnlineSettings().dense_model_dir
                tokenizer = load_e5_tokenizer(model_dir)
                metadata = {
                    "model_id": DENSE_MODEL_ID,
                    "model_revision": DENSE_MODEL_REVISION,
                    "model_safetensors_sha256": DENSE_MODEL_SHA256,
                    "tokenizer_class": type(tokenizer).__name__,
                    "tokenizer_json_sha256": sha256_file(model_dir / "tokenizer.json"),
                    "tokenizer_config_sha256": sha256_file(model_dir / "tokenizer_config.json"),
                    "sentence_bert_config_sha256": sha256_file(model_dir / "sentence_bert_config.json"),
                    "max_sequence_length": tokenizer.model_max_length,
                    "prefix": PASSAGE_PREFIX,
                }
                self.kb_root.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix=".kb-build-", dir=self.kb_root) as temporary:
                    staging_root = Path(temporary)
                    build_knowledge_base(
                        documents, kb_id, staging_root, tokenizer, metadata,
                        config=ChunkingConfig(), max_file_bytes=DEFAULT_MAX_FILE_BYTES,
                    )
                    prepare_knowledge_base_embeddings(
                        kb_id, kb_root=staging_root, cache_root=self.cache_root,
                        model_dir=model_dir, batch_size=8, torch_threads=4,
                    )
                    if artifact.exists() or artifact.is_symlink():
                        raise KBConflictError("KB artifact đã tồn tại; không ghi đè.")
                    os.replace(staging_root / kb_id, artifact)
                    try:
                        kb = load_knowledge_base(kb_id, self.kb_root)
                        with self.repository.lock(kb_id) as (session, current):
                            if current is None or current.status != "BUILDING":
                                raise KBConflictError("Build không còn quyền công bố KB.")
                            by_path = {item.relative_path: item for item in current.documents}
                            if set(by_path) != {item["source_path"] for item in kb.documents}:
                                raise ValueError("Artifact documents không khớp metadata PostgreSQL.")
                            for item in kb.documents:
                                if by_path[item["source_path"]].sha256 != item["sha256"]:
                                    raise ValueError("Artifact SHA-256 không khớp metadata PostgreSQL.")
                                by_path[item["source_path"]].artifact_document_id = item["document_id"]
                            current.status = "READY"
                            current.error_code = None
                            current.manifest_sha256 = sha256_file(artifact / "manifest.json")
                    except Exception:
                        # Nếu không thể ghi READY, rút artifact mới về staging.
                        os.replace(artifact, staging_root / kb_id)
                        raise
            except Exception as error:
                try:
                    self._write_state(kb_id, "FAILED", type(error).__name__)
                except KBConflictError:
                    pass  # Giữ lỗi gốc nếu worker khác đã chuyển trạng thái.
                raise
        finally:
            lock.release()
        return self.get(kb_id)


def create_kb_management(manager: KnowledgeBaseServiceManager) -> KnowledgeBaseManagementService:
    """Khởi tạo PostgreSQL một lần và nhập metadata cũ theo cách idempotent."""
    load_project_env()
    root = Path(os.environ.get("SUPPORTRAG_UPLOAD_ROOT", "data/runtime/uploads"))
    if not root.is_absolute():
        root = ROOT / root
    repository = KBRepository(make_engine())
    service = KnowledgeBaseManagementService(
        getattr(manager, "kb_root", ROOT / "data/runtime/knowledge_bases"), root.resolve(),
        repository=repository, retrieval_manager=manager,
    )
    try:
        service.reconcile_startup()
    except Exception:
        service.close()
        raise
    return service
