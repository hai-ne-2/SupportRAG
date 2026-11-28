"""M9.3A: metadata/migration offline; PostgreSQL thật chỉ dùng database test riêng."""

from __future__ import annotations

import os
from io import StringIO
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from support_rag.core.config import ROOT
from support_rag.storage.db import database_url, make_engine, make_session_factory, transaction
from support_rag.storage.models import Base, DocumentRecord, KnowledgeBaseRecord


def migration_config(*, output_buffer=None) -> Config:
    config = Config(str(ROOT / "alembic.ini"), output_buffer=output_buffer)
    config.attributes["database_url"] = "postgresql+psycopg://test:placeholder@localhost/supportrag_test"
    return config


def test_models_have_two_tables_and_required_constraints():
    assert set(Base.metadata.tables) == {"knowledge_bases", "documents"}
    kb = Base.metadata.tables["knowledge_bases"]
    docs = Base.metadata.tables["documents"]
    assert [column.name for column in kb.primary_key.columns] == ["kb_id"]
    assert [column.name for column in docs.primary_key.columns] == ["id"]
    assert {column.name for column in kb.columns} == {
        "kb_id", "kind", "status", "error_code", "manifest_sha256", "created_at", "updated_at",
    }
    assert {column.name for column in docs.columns} == {
        "id", "kb_id", "relative_path", "format", "size_bytes", "sha256",
        "artifact_document_id", "created_at",
    }
    foreign_keys = [c for c in docs.constraints if isinstance(c, ForeignKeyConstraint)]
    assert len(foreign_keys) == 1
    assert foreign_keys[0].ondelete == "RESTRICT"
    assert list(foreign_keys[0].elements)[0].target_fullname == "knowledge_bases.kb_id"
    uniques = {tuple(col.name for col in c.columns) for c in docs.constraints if isinstance(c, UniqueConstraint)}
    assert {("kb_id", "relative_path"), ("kb_id", "artifact_document_id")} <= uniques
    checks = {c.name for table in (kb, docs) for c in table.constraints if isinstance(c, CheckConstraint)}
    assert {"ck_knowledge_bases_kind", "ck_knowledge_bases_status",
            "ck_documents_format", "ck_documents_size_bytes", "ck_documents_relative_path"} <= checks
    assert "UUID" in str(docs.c.id.type)
    assert kb.c.created_at.type.timezone and kb.c.updated_at.type.timezone


def test_database_url_is_postgresql_only_and_never_exposes_password(monkeypatch):
    monkeypatch.setattr("support_rag.storage.db.load_project_env", lambda: None)
    monkeypatch.delenv("SUPPORTRAG_DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="Thiếu SUPPORTRAG_DATABASE_URL"):
        database_url()
    for bad in ("sqlite:///local.db", "postgresql://user:secret@localhost/db", "not-a-url-secret"):
        with pytest.raises(ValueError) as error:
            database_url(bad)
        assert "secret" not in str(error.value)
    url = "postgresql+psycopg://user:secret@localhost/supportrag_test"
    assert database_url(url) == url
    engine = make_engine(url)  # create_engine không mở network connection tại đây.
    try:
        factory = make_session_factory(engine)
        assert factory.kw["bind"] is engine
    finally:
        engine.dispose()


def test_alembic_offline_upgrade_and_downgrade_match_schema():
    output = StringIO()
    command.upgrade(migration_config(output_buffer=output), "head", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE knowledge_bases" in sql
    assert "CREATE TABLE documents" in sql
    for name in ("pk_knowledge_bases", "pk_documents", "fk_documents_kb_id_knowledge_bases",
                 "uq_documents_kb_id_relative_path", "ck_knowledge_bases_status", "ck_documents_relative_path"):
        assert name in sql
    assert "UUID" in sql and "TIMESTAMP WITH TIME ZONE" in sql
    assert "placeholder" not in sql
    output = StringIO()
    command.downgrade(migration_config(output_buffer=output), "head:base", sql=True)
    assert "DROP TABLE documents" in output.getvalue()
    assert "DROP TABLE knowledge_bases" in output.getvalue()


@pytest.fixture(scope="module")
def postgres_test_engine():
    """Chỉ chạm database test riêng khi người vận hành opt-in rõ ràng."""
    if os.environ.get("SUPPORTRAG_RUN_DB_TESTS") != "1":
        pytest.skip("Chưa bật kiểm thử PostgreSQL thật.")
    value = os.environ.get("SUPPORTRAG_TEST_DATABASE_URL", "")
    if not value or make_url(value).database != "supportrag_test":
        pytest.fail("Chỉ cho phép SUPPORTRAG_TEST_DATABASE_URL trỏ tới database supportrag_test.")
    engine = make_engine(value)
    config = migration_config()
    config.attributes["database_url"] = value
    try:
        with engine.connect() as connection:
            existing = connection.exec_driver_sql(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema NOT IN ('pg_catalog', 'information_schema')"
            ).scalar_one()
            if existing:
                pytest.fail("Database test phải trống trước khi chạy migration; không sửa database sẵn có.")
        command.upgrade(config, "head")
        yield engine
        command.downgrade(config, "base")
        # Alembic giữ bảng version rỗng sau downgrade; dọn để test DB tái sử dụng được.
        with engine.begin() as connection:
            if connection.exec_driver_sql("SELECT current_database()").scalar_one() != "supportrag_test":
                pytest.fail("Teardown chỉ được phép chạy trên supportrag_test.")
            remaining = connection.exec_driver_sql(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema NOT IN ('pg_catalog', 'information_schema')"
            ).scalars().all()
            if remaining != ["alembic_version"]:
                pytest.fail("Teardown gặp bảng ngoài alembic_version; không tự xóa.")
            if connection.exec_driver_sql("SELECT count(*) FROM alembic_version").scalar_one() != 0:
                pytest.fail("alembic_version còn dữ liệu; không tự xóa.")
            connection.exec_driver_sql("DROP TABLE alembic_version")
    finally:
        engine.dispose()


def test_postgres_migration_real(postgres_test_engine):
    inspector = inspect(postgres_test_engine)
    assert {"knowledge_bases", "documents"} <= set(inspector.get_table_names())
    assert {row["name"] for row in inspector.get_foreign_keys("documents")} == {
        "fk_documents_kb_id_knowledge_bases"
    }


def test_postgres_constraints_and_transaction_rollback(postgres_test_engine):
    factory = make_session_factory(postgres_test_engine)
    kb_id = "kb_test_" + uuid4().hex[:8]
    with transaction(factory) as session:
        session.add(KnowledgeBaseRecord(kb_id=kb_id, kind="managed", status="CREATED"))
    with pytest.raises(RuntimeError):
        with transaction(factory) as session:
            session.add(KnowledgeBaseRecord(kb_id="rollback_" + uuid4().hex[:8], kind="managed", status="READY"))
            session.flush()
            raise RuntimeError("rollback synthetic")
    with factory() as session:
        assert session.scalar(select(KnowledgeBaseRecord).where(KnowledgeBaseRecord.kb_id == kb_id)) is not None
        assert session.scalar(select(KnowledgeBaseRecord).where(KnowledgeBaseRecord.kb_id.like("rollback_%"))) is None
    with pytest.raises(IntegrityError):
        with transaction(factory) as session:
            session.add(KnowledgeBaseRecord(kb_id=kb_id, kind="managed", status="CREATED"))
            session.flush()
    with pytest.raises(IntegrityError):
        with transaction(factory) as session:
            session.add(KnowledgeBaseRecord(kb_id="badstatus", kind="managed", status="INVALID"))
            session.flush()
    with transaction(factory) as session:
        session.add(DocumentRecord(kb_id=kb_id, relative_path="notes.md", format="md",
                                   size_bytes=4, sha256="a" * 64))
    for record in (
        DocumentRecord(kb_id=kb_id, relative_path="notes.md", format="md", size_bytes=4, sha256="a" * 64),
        DocumentRecord(kb_id="missing", relative_path="other.md", format="md", size_bytes=4, sha256="a" * 64),
        DocumentRecord(kb_id=kb_id, relative_path="../escape.md", format="md", size_bytes=4, sha256="a" * 64),
    ):
        with pytest.raises(IntegrityError):
            with transaction(factory) as session:
                session.add(record)
                session.flush()
