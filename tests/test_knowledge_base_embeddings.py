"""Kiểm tra embeddings/cache KB bằng encoder giả và artifacts trong tmp_path."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from test_knowledge_base_reader import make_kb, refresh_manifest
from support_rag.core.io import write_jsonl_atomic
from support_rag.ingestion.artifacts import read_jsonl_objects
from support_rag.ingestion.knowledge_base import load_knowledge_base
from support_rag.services import resources
from scripts.encode_knowledge_base import main, parse_args


MODEL = {
    "model_id": "fake-e5", "model_revision": "revision-a",
    "model_safetensors_sha256": "fake-hash", "embedding_dimension": 3,
    "max_sequence_length": 512, "tokenizer": "fake-a",
}


class FakeEncoder:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict]] = []

    def encode(self, inputs, **kwargs):
        self.calls.append((list(inputs), kwargs))
        return np.asarray([[index + 1, 2, 3] for index in range(len(inputs))], dtype=np.float32)


@pytest.fixture
def setup(tmp_path: Path):
    root = tmp_path / "kbs"
    make_kb(root)
    encoder = FakeEncoder()
    created = []

    def factory():
        created.append(True)
        return encoder

    def run(kb_id="fixture", metadata=None, batch_size=2):
        return resources.cache_knowledge_base_embeddings(
            kb_id, factory, metadata or MODEL, kb_root=root,
            cache_root=tmp_path / "cache", batch_size=batch_size,
        )

    return root, encoder, created, run


def test_first_encode_and_cache_hit_preserve_mapping(setup) -> None:
    root, encoder, created, run = setup
    kb = load_knowledge_base("fixture", root)
    first = run()
    assert not first.cache_hit and len(created) == len(encoder.calls) == 1
    assert first.entry.doc_ids == tuple(doc.doc_id for doc in kb.corpus)
    assert encoder.calls[0][0] == ["passage: " + doc.text for doc in kb.corpus]
    assert encoder.calls[0][1] == {
        "batch_size": 2, "show_progress_bar": False, "convert_to_numpy": True,
        "normalize_embeddings": True, "precision": "float32",
    }
    assert first.entry.embeddings.shape == (3, 3)
    assert first.entry.embeddings.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(first.entry.embeddings, axis=1), 1, atol=1e-6)
    before = {p.name: p.read_bytes() for p in first.entry.directory.iterdir()}
    second = run()
    assert second.cache_hit and len(created) == len(encoder.calls) == 1
    assert second.timings_seconds["encode"] == second.timings_seconds["model_load"] == 0
    np.testing.assert_array_equal(first.entry.embeddings, second.entry.embeddings)
    assert before == {p.name: p.read_bytes() for p in second.entry.directory.iterdir()}


@pytest.mark.parametrize("field,value", [
    ("model_id", "fake-b"), ("model_revision", "rev-b"),
    ("model_safetensors_sha256", "hash-b"), ("max_sequence_length", 256),
    ("tokenizer", "fake-b"),
])
def test_model_or_encoding_configuration_changes_cache(setup, field, value) -> None:
    _, encoder, _, run = setup
    first = run()
    second = run(metadata={**MODEL, field: value})
    assert not second.cache_hit and first.entry.directory != second.entry.directory
    assert len(encoder.calls) == 2 and first.entry.directory.is_dir()


def test_batch_configuration_changes_cache(setup) -> None:
    _, _, _, run = setup
    assert run().entry.directory != run(batch_size=1).entry.directory


@pytest.mark.parametrize("change", ["text", "order"])
def test_changed_corpus_text_or_order_is_not_reused(setup, change) -> None:
    root, encoder, _, run = setup
    first = run()
    directory = root / "fixture"
    chunks = list(read_jsonl_objects(directory / "chunks.jsonl"))
    if change == "order":
        chunks = chunks[2:] + chunks[:2]
    else:
        docs = list(read_jsonl_objects(directory / "documents.jsonl"))
        docs[0]["text_units"][0]["text"] = docs[0]["text_units"][0]["text"].replace("Minh", "Linh")
        chunks[0]["text"] = chunks[0]["text"].replace("Minh", "Linh")
        write_jsonl_atomic(directory / "documents.jsonl", docs)
    write_jsonl_atomic(directory / "chunks.jsonl", chunks)
    write_jsonl_atomic(directory / "corpus.jsonl", [{"doc_id": c["chunk_id"], "text": c["text"]} for c in chunks])
    refresh_manifest(directory)
    second = run()
    assert not second.cache_hit and len(encoder.calls) == 2
    assert first.entry.directory != second.entry.directory
    assert second.entry.doc_ids == tuple(c["chunk_id"] for c in chunks)


def test_kbs_with_identical_corpus_are_isolated(setup) -> None:
    root, encoder, _, run = setup
    make_kb(root, "other")
    first, second = run(), run("other")
    assert first.entry.metadata["corpus_sha256"] == second.entry.metadata["corpus_sha256"]
    assert first.entry.directory != second.entry.directory
    assert first.entry.directory.parent.name == "fixture"
    assert second.entry.directory.parent.name == "other"
    assert len(encoder.calls) == 2


@pytest.mark.parametrize("damage", ["nan", "finite_values", "ids", "missing", "metadata"])
def test_corrupt_cache_fails_without_reencoding_or_repair(setup, damage) -> None:
    _, encoder, _, run = setup
    result = run()
    directory = result.entry.directory
    if damage in ("nan", "finite_values"):
        matrix = result.entry.embeddings.copy()
        matrix[0] = np.nan if damage == "nan" else matrix[0][::-1]
        np.save(directory / "embeddings.npy", matrix)
    elif damage == "ids":
        (directory / "doc_ids.json").write_text(json.dumps(list(reversed(result.entry.doc_ids))))
    elif damage == "missing":
        (directory / "embeddings.npy").unlink()
    else:
        (directory / "metadata.json").write_text("{}")
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    with pytest.raises(ValueError):
        run()
    assert len(encoder.calls) == 1
    assert before == {p.name: p.read_bytes() for p in directory.iterdir()}


@pytest.mark.parametrize("stage", ["numpy_write", "metadata_write", "publish"])
def test_failed_cache_write_never_publishes_complete_entry(setup, monkeypatch, stage) -> None:
    root, _, _, run = setup
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise OSError("simulated write failure")
        if stage == "numpy_write":
            patch.setattr("support_rag.retrieval.embedding_cache.np.save", fail)
        elif stage == "metadata_write":
            original = Path.write_text
            def write(path, *args, **kwargs):
                if path.name == "metadata.json":
                    return fail()
                return original(path, *args, **kwargs)
            patch.setattr(Path, "write_text", write)
        else:
            patch.setattr(Path, "replace", fail)
        with pytest.raises(OSError, match="simulated"):
            run()
    assert list((root.parent / "cache/fixture").iterdir()) == []
    assert not run().cache_hit


def test_wrong_encoder_dimension_does_not_publish(setup) -> None:
    root, _, _, run = setup
    with pytest.raises(ValueError, match="dimension"):
        run(metadata={**MODEL, "embedding_dimension": 4})
    assert not (root.parent / "cache").exists()


def test_invalid_kb_never_initializes_encoder(setup) -> None:
    _, _, created, run = setup
    with pytest.raises(FileNotFoundError):
        run("missing")
    assert created == []


def test_local_entry_cache_hit_skips_model_load(setup, monkeypatch) -> None:
    root, encoder, _, _ = setup
    loads = []
    monkeypatch.setattr(resources, "_local_e5_metadata", lambda *args: MODEL)
    def load(*args):
        loads.append(True)
        return encoder
    monkeypatch.setattr(resources, "_load_local_e5", load)
    kwargs = {"kb_root": root, "cache_root": root.parent / "cache"}
    assert not resources.prepare_knowledge_base_embeddings("fixture", **kwargs).cache_hit
    assert resources.prepare_knowledge_base_embeddings("fixture", **kwargs).cache_hit
    assert len(loads) == len(encoder.calls) == 1


def test_cli_help_and_error_do_not_encode(monkeypatch, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args(["--help"])
    assert exc.value.code == 0
    def missing(*args, **kwargs):
        raise FileNotFoundError("missing synthetic fixture")
    monkeypatch.setattr("scripts.encode_knowledge_base.prepare_knowledge_base_embeddings", missing)
    assert main(["--kb-id", "missing"]) == 1
    assert "missing synthetic fixture" in capsys.readouterr().err
