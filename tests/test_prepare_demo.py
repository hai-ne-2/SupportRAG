"""Script fresh clone chỉ publish checkpoint hợp lệ và dùng CLI hiện có."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts import prepare_demo


def test_existing_checkpoint_is_reused_without_network(tmp_path, monkeypatch):
    target = tmp_path / "models" / "e5"
    target.mkdir(parents=True)
    (target / "marker").write_text("valid", encoding="utf-8")

    def no_download(**kwargs):
        raise AssertionError("Checkpoint hợp lệ không được tải lại")

    monkeypatch.setattr("huggingface_hub.snapshot_download", no_download)
    status = prepare_demo._ensure_checkpoint(
        "org/model", "revision", target, ("marker",),
        lambda path: assert_marker(path), offline=False,
    )
    assert status == "reused"


def assert_marker(path: Path) -> None:
    assert (path / "marker").read_text(encoding="utf-8") == "valid"


def test_invalid_existing_checkpoint_is_not_replaced(tmp_path, monkeypatch):
    target = tmp_path / "model"
    target.mkdir()
    (target / "marker").write_text("invalid", encoding="utf-8")
    monkeypatch.setattr("huggingface_hub.snapshot_download", lambda **kwargs: pytest.fail("Unexpected download"))
    with pytest.raises(AssertionError):
        prepare_demo._ensure_checkpoint(
            "org/model", "revision", target, ("marker",), assert_marker, offline=False,
        )
    assert (target / "marker").read_text(encoding="utf-8") == "invalid"


def test_missing_checkpoint_offline_does_not_create_directory(tmp_path):
    target = tmp_path / "model"
    with pytest.raises(FileNotFoundError):
        prepare_demo._ensure_checkpoint(
            "org/model", "revision", target, ("marker",), assert_marker, offline=True,
        )
    assert not target.exists()


def test_download_uses_pinned_revision_and_atomic_publish(tmp_path, monkeypatch):
    target = tmp_path / "models" / "e5"
    calls = []

    def fake_download(**kwargs):
        calls.append(kwargs)
        (Path(kwargs["local_dir"]) / "marker").write_text("valid", encoding="utf-8")

    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setattr("huggingface_hub.snapshot_download", fake_download)
    status = prepare_demo._ensure_checkpoint(
        "org/model", "abc123", target, ("marker",), assert_marker, offline=False,
    )
    assert status == "downloaded"
    assert_marker(target)
    assert calls[0]["repo_id"] == "org/model"
    assert calls[0]["revision"] == "abc123"
    assert calls[0]["allow_patterns"] == ["marker"]
    assert not list(target.parent.glob(".e5-download-*"))


def test_failed_download_leaves_no_published_checkpoint(tmp_path, monkeypatch):
    target = tmp_path / "models" / "e5"

    def fail_download(**kwargs):
        (Path(kwargs["local_dir"]) / "partial").write_text("partial", encoding="utf-8")
        raise ConnectionError("network failed")

    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setattr("huggingface_hub.snapshot_download", fail_download)
    with pytest.raises(RuntimeError, match="ConnectionError"):
        prepare_demo._ensure_checkpoint(
            "org/model", "revision", target, ("marker",), assert_marker, offline=False,
        )
    assert not target.exists()
    assert not list(target.parent.glob(".e5-download-*"))


def test_cli_uses_existing_entry_point_offline(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr(prepare_demo.subprocess, "run", fake_run)
    prepare_demo._run_cli(tmp_path, "build_knowledge_base.py", "--kb-id", "meeting_full")
    command, options = calls[0]
    assert command[1] == str(tmp_path / "scripts/build_knowledge_base.py")
    assert command[2:] == ["--kb-id", "meeting_full"]
    assert options["env"]["HF_HUB_OFFLINE"] == "1"
    assert options["env"]["TRANSFORMERS_OFFLINE"] == "1"
