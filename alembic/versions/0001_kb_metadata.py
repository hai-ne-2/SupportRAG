"""Tạo hai bảng metadata KB; không chạm vào artifact hoặc dữ liệu M8.

Revision ID: 0001_kb_metadata
Revises:
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0001_kb_metadata"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_bases",
        sa.Column("kb_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kb_id ~ '^[a-z][a-z0-9_-]{0,63}$'", name="ck_knowledge_bases_kb_id"),
        sa.CheckConstraint("kind IN ('managed', 'prebuilt')", name="ck_knowledge_bases_kind"),
        sa.CheckConstraint(
            "status IN ('CREATED', 'UPLOADED', 'BUILDING', 'READY', 'FAILED')",
            name="ck_knowledge_bases_status",
        ),
        sa.CheckConstraint(
            "manifest_sha256 IS NULL OR manifest_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_bases_manifest_sha256",
        ),
        sa.PrimaryKeyConstraint("kb_id", name="pk_knowledge_bases"),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.UUID(as_uuid=True), nullable=False),
        sa.Column("kb_id", sa.String(length=64), nullable=False),
        sa.Column("relative_path", sa.String(length=255), nullable=False),
        sa.Column("format", sa.String(length=3), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("artifact_document_id", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("format IN ('pdf', 'txt', 'md')", name="ck_documents_format"),
        sa.CheckConstraint("size_bytes > 0", name="ck_documents_size_bytes"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_documents_sha256"),
        sa.CheckConstraint(
            "relative_path <> '' AND left(relative_path, 1) <> '/' "
            "AND position('..' in relative_path) = 0 AND position(chr(92) in relative_path) = 0",
            name="ck_documents_relative_path",
        ),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["knowledge_bases.kb_id"], name="fk_documents_kb_id_knowledge_bases",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("kb_id", "relative_path", name="uq_documents_kb_id_relative_path"),
        sa.UniqueConstraint(
            "kb_id", "artifact_document_id", name="uq_documents_kb_id_artifact_document_id",
        ),
    )


def downgrade() -> None:
    op.drop_table("documents")
    op.drop_table("knowledge_bases")
