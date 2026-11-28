"""Giữ entry point `support_rag.api:app` cho server và callers hiện có."""

from support_rag.api.app import app, create_app

__all__ = ["app", "create_app"]
