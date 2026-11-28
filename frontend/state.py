"""Lịch sử chat chỉ tồn tại trong phiên Streamlit và được tách theo KB ID."""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any


def history_for(state: MutableMapping[str, Any], kb_id: str) -> list[dict]:
    histories = state.setdefault("kb_histories", {})
    return histories.setdefault(kb_id, [])


def select_kb(state: MutableMapping[str, Any], kb_id: str) -> None:
    state["selected_kb"] = kb_id
    history_for(state, kb_id)


def clear_history(state: MutableMapping[str, Any], kb_id: str) -> None:
    state.setdefault("kb_histories", {})[kb_id] = []


def record_answer(state: MutableMapping[str, Any], kb_id: str, question: str, response: dict) -> None:
    history = history_for(state, kb_id)
    history.append({"role": "user", "content": question})
    history.append({"role": "assistant", "content": response["answer"], "response": response})
