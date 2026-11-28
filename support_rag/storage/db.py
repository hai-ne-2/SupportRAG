"""Tạo engine dùng chung và transaction ngắn; không kết nối khi import module."""

from __future__ import annotations

import os
from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from support_rag.core.config import load_project_env


def database_url(value: str | None = None) -> str:
    """Chỉ nhận URL Psycopg/PostgreSQL; không đưa credentials vào lỗi."""
    if value is None:
        load_project_env()
        value = os.environ.get("SUPPORTRAG_DATABASE_URL")
    if not value:
        raise ValueError("Thiếu SUPPORTRAG_DATABASE_URL.")
    try:
        url = make_url(value)
    except Exception:
        raise ValueError("SUPPORTRAG_DATABASE_URL không hợp lệ.") from None
    if url.drivername != "postgresql+psycopg" or not url.database:
        raise ValueError("SUPPORTRAG_DATABASE_URL phải dùng postgresql+psycopg và có tên database.")
    return value


def make_engine(value: str | None = None) -> Engine:
    """Một Engine/connection pool cho vòng đời ứng dụng; caller chịu trách nhiệm dispose."""
    return create_engine(database_url(value), pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Session mới dùng lại pool của Engine thay vì tạo connection cấu hình mới."""
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def transaction(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Commit nếu thành công; rollback và đóng Session khi có lỗi."""
    with factory.begin() as session:
        yield session
