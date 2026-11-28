"""Hai bảng metadata KB; nội dung file, chunks và embeddings ở filesystem."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, MetaData, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
    })


class KnowledgeBaseRecord(Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (
        CheckConstraint("kb_id ~ '^[a-z][a-z0-9_-]{0,63}$'", name="kb_id"),
        CheckConstraint("kind IN ('managed', 'prebuilt')", name="kind"),
        CheckConstraint("status IN ('CREATED', 'UPLOADED', 'BUILDING', 'READY', 'FAILED')", name="status"),
        CheckConstraint("manifest_sha256 IS NULL OR manifest_sha256 ~ '^[0-9a-f]{64}$'", name="manifest_sha256"),
    )

    kb_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(100))
    manifest_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False,
    )
    documents: Mapped[list[DocumentRecord]] = relationship(back_populates="knowledge_base")


class DocumentRecord(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("kb_id", "relative_path", name="uq_documents_kb_id_relative_path"),
        UniqueConstraint("kb_id", "artifact_document_id", name="uq_documents_kb_id_artifact_document_id"),
        CheckConstraint("format IN ('pdf', 'txt', 'md')", name="format"),
        CheckConstraint("size_bytes > 0", name="size_bytes"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256"),
        CheckConstraint(
            "relative_path <> '' AND left(relative_path, 1) <> '/' "
            "AND position('..' in relative_path) = 0 AND position(chr(92) in relative_path) = 0",
            name="relative_path",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    kb_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("knowledge_bases.kb_id", ondelete="RESTRICT"), nullable=False,
    )
    relative_path: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(3), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_document_id: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    knowledge_base: Mapped[KnowledgeBaseRecord] = relationship(back_populates="documents")
