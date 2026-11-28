"""Metadata KB trong PostgreSQL; mọi thao tác ghi dùng transaction ngắn."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, selectinload, sessionmaker

from support_rag.storage.db import make_session_factory, transaction
from support_rag.storage.models import DocumentRecord, KnowledgeBaseRecord


class KBRepository:
    """Giữ một Engine/pool cho vòng đời app, không sở hữu files hay embeddings."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.sessions: sessionmaker[Session] = make_session_factory(engine)

    def close(self) -> None:
        self.engine.dispose()

    def get(self, kb_id: str) -> KnowledgeBaseRecord | None:
        with self.sessions() as session:
            return session.scalar(
                select(KnowledgeBaseRecord)
                .options(selectinload(KnowledgeBaseRecord.documents))
                .where(KnowledgeBaseRecord.kb_id == kb_id)
            )

    def list(self) -> list[KnowledgeBaseRecord]:
        with self.sessions() as session:
            return list(session.scalars(
                select(KnowledgeBaseRecord)
                .options(selectinload(KnowledgeBaseRecord.documents))
                .order_by(KnowledgeBaseRecord.kb_id)
            ))

    def create(self, record: KnowledgeBaseRecord) -> None:
        with transaction(self.sessions) as session:
            session.add(record)

    @contextmanager
    def lock(self, kb_id: str) -> Iterator[tuple[Session, KnowledgeBaseRecord | None]]:
        """Khóa row xuyên suốt thao tác publish file và cập nhật metadata."""
        with transaction(self.sessions) as session:
            record = session.scalar(
                select(KnowledgeBaseRecord)
                .options(selectinload(KnowledgeBaseRecord.documents))
                .where(KnowledgeBaseRecord.kb_id == kb_id).with_for_update()
            )
            yield session, record

    def transition(self, kb_id: str, old: tuple[str, ...], new: str,
                   *, error_code: str | None = None, manifest_sha256: str | None = None) -> bool:
        """UPDATE có điều kiện ngăn hai worker cùng claim BUILDING."""
        with transaction(self.sessions) as session:
            values = {"status": new, "error_code": error_code}
            if new == "BUILDING" or manifest_sha256 is not None:
                values["manifest_sha256"] = manifest_sha256
            statement = (
                update(KnowledgeBaseRecord)
                .where(KnowledgeBaseRecord.kb_id == kb_id,
                       KnowledgeBaseRecord.status.in_(old))
                .values(**values)
            )
            return session.execute(statement).rowcount == 1


def document_record(kb_id: str, *, name: str, size_bytes: int,
                    sha256: str, artifact_document_id: str | None = None) -> DocumentRecord:
    """Đường dẫn trong DB luôn tương đối với thư mục documents của KB."""
    return DocumentRecord(kb_id=kb_id, relative_path=name, format=name.rsplit(".", 1)[-1].lower(),
                          size_bytes=size_bytes, sha256=sha256,
                          artifact_document_id=artifact_document_id)
