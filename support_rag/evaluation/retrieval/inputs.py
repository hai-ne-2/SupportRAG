"""Đọc và kiểm tra query, qrels, Development inputs theo ID và hash."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from support_rag.core.io import sha256_file
from support_rag.core.models import Document
from support_rag.ingestion.artifacts import load_corpus, read_jsonl_objects as _read_jsonl


PRIMARY_SIMPLE = "Domain-Specific Simple"
PRIMARY_COMPLEX = "Domain-Specific Complex"
SECONDARY_GENERAL = "General"


@dataclass(frozen=True)
class Query:
    """Query được nối với qrels bằng query_id, không theo thứ tự dòng."""
    query_id: str
    text: str
    query_type: str


@dataclass(frozen=True)
class EvaluationInputs:
    """Corpus, query và qrels của artifact M1.5 đã kiểm tra."""
    corpus: tuple[Document, ...]
    primary_queries: tuple[Query, ...]
    secondary_queries: tuple[Query, ...]
    primary_qrels: dict[str, set[str]]
    secondary_qrels: dict[str, set[str]]
    manifest: dict[str, Any]


def load_queries(path: Path) -> tuple[Query, ...]:
    """Đọc query JSONL, giữ nguyên question text và type."""
    queries: list[Query] = []
    for record in _read_jsonl(path):
        if set(record) != {"query_id", "text", "type"}:
            raise ValueError(f"Unexpected query fields: {sorted(record)}")
        if not isinstance(record["query_id"], str) or not record["query_id"]:
            raise ValueError("Query ID must be a non-empty string.")
        if not isinstance(record["text"], str):
            raise ValueError("Query text must be a string.")
        if not isinstance(record["type"], str) or not record["type"]:
            raise ValueError("Query type must be a non-empty string.")
        queries.append(
            Query(
                query_id=record["query_id"],
                text=record["text"],
                query_type=record["type"],
            )
        )
    if len({query.query_id for query in queries}) != len(queries):
        raise ValueError("Queries contain duplicate query_id values.")
    return tuple(queries)


def load_qrels(path: Path) -> dict[str, set[str]]:
    """Đọc qrels dương theo ID; không tự suy identity mapping."""
    qrels: dict[str, set[str]] = {}
    with path.open("r", encoding="utf-8", newline="") as input_file:
        reader = csv.DictReader(input_file, delimiter="\t")
        expected_fields = {"query_id", "doc_id", "relevance"}
        if set(reader.fieldnames or ()) != expected_fields:
            raise ValueError(
                f"Qrels fields must be {sorted(expected_fields)}, "
                f"received {reader.fieldnames}."
            )
        for line_number, row in enumerate(reader, start=2):
            query_id = row["query_id"]
            doc_id = row["doc_id"]
            try:
                relevance = int(row["relevance"])
            except (TypeError, ValueError) as error:
                raise ValueError(f"Invalid relevance at {path}:{line_number}.") from error
            if not query_id or not doc_id:
                raise ValueError(f"Empty qrels ID at {path}:{line_number}.")
            if relevance <= 0:
                continue
            relevant_docs = qrels.setdefault(query_id, set())
            if doc_id in relevant_docs:
                raise ValueError(
                    f"Duplicate positive qrel ({query_id}, {doc_id}) in {path}."
                )
            relevant_docs.add(doc_id)
    return qrels


def validate_evaluation_set(
    queries: Sequence[Query],
    qrels: Mapping[str, set[str]],
    corpus_doc_ids: set[str],
) -> None:
    """Yêu cầu ground truth hợp lệ cho từng query được đánh giá."""
    query_ids = {query.query_id for query in queries}
    if set(qrels) != query_ids:
        missing = sorted(query_ids - set(qrels))
        extra = sorted(set(qrels) - query_ids)
        raise ValueError(
            f"Qrels/query ID mismatch; missing={missing[:10]}, extra={extra[:10]}."
        )
    orphan_doc_ids = sorted(
        {
            doc_id
            for relevant_docs in qrels.values()
            for doc_id in relevant_docs
            if doc_id not in corpus_doc_ids
        }
    )
    if orphan_doc_ids:
        raise ValueError(f"Qrels reference missing doc IDs: {orphan_doc_ids[:10]}")
    empty_ground_truth = sorted(
        query_id for query_id, doc_ids in qrels.items() if not doc_ids
    )
    if empty_ground_truth:
        raise ValueError(f"Queries without positive qrels: {empty_ground_truth[:10]}")


def load_evaluation_inputs(data_dir: Path) -> EvaluationInputs:
    """Nạp artifact M1.5 và đối chiếu hash trong manifest."""
    paths = {
        "corpus.jsonl": data_dir / "corpus.jsonl",
        "queries_primary.jsonl": data_dir / "queries_primary.jsonl",
        "queries_secondary.jsonl": data_dir / "queries_secondary.jsonl",
        "qrels_primary.tsv": data_dir / "qrels_primary.tsv",
        "qrels_secondary.tsv": data_dir / "qrels_secondary.tsv",
        "manifest.json": data_dir / "manifest.json",
    }
    missing_files = [str(path) for path in paths.values() if not path.is_file()]
    if missing_files:
        raise FileNotFoundError(f"Missing input artifacts: {missing_files}")

    manifest = json.loads(paths["manifest.json"].read_text(encoding="utf-8"))
    for filename, expected in manifest.get("files", {}).items():
        artifact_path = data_dir / filename
        actual_hash = sha256_file(artifact_path)
        if actual_hash != expected.get("sha256"):
            raise ValueError(f"Input hash mismatch for {filename}.")

    corpus = load_corpus(paths["corpus.jsonl"])
    primary_queries = load_queries(paths["queries_primary.jsonl"])
    secondary_queries = load_queries(paths["queries_secondary.jsonl"])
    primary_qrels = load_qrels(paths["qrels_primary.tsv"])
    secondary_qrels = load_qrels(paths["qrels_secondary.tsv"])
    corpus_doc_ids = {document.doc_id for document in corpus}
    validate_evaluation_set(primary_queries, primary_qrels, corpus_doc_ids)
    validate_evaluation_set(secondary_queries, secondary_qrels, corpus_doc_ids)
    if {query.query_id for query in primary_queries} & {
        query.query_id for query in secondary_queries
    }:
        raise ValueError("Primary and secondary query IDs overlap.")

    return EvaluationInputs(
        corpus=corpus,
        primary_queries=primary_queries,
        secondary_queries=secondary_queries,
        primary_qrels=primary_qrels,
        secondary_qrels=secondary_qrels,
        manifest=manifest,
    )


@dataclass(frozen=True)
class DevelopmentInputs:
    """Development subset cùng hash nguồn và split để kiểm tra provenance."""
    corpus: tuple[Document, ...]
    queries: tuple[Query, ...]
    qrels: dict[str, set[str]]
    source_manifest: dict[str, Any]
    split_manifest: dict[str, Any]
    corpus_sha256: str
    split_manifest_sha256: str
    full_development_count: int


def _read_jsonl_objects(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"Expected object at {path}:{line_number}.")
            records.append(value)
    return records


def load_development_inputs(
    data_dir: Path,
    split_dir: Path,
    *,
    query_limit: int | None,
) -> DevelopmentInputs:
    """Chỉ nạp Development IDs/qrels rồi nối với query text theo ID."""
    if query_limit is not None and query_limit <= 0:
        raise ValueError("query_limit must be positive.")
    source = load_evaluation_inputs(data_dir)
    split_manifest_path = split_dir / "split_manifest.json"
    split_manifest = json.loads(split_manifest_path.read_text(encoding="utf-8"))
    if split_manifest.get("source") != source.manifest.get("source"):
        raise ValueError("Split source metadata does not match M1.5 artifacts.")
    if split_manifest.get("source_artifacts") != source.manifest.get("files"):
        raise ValueError("Split source artifact hashes do not match M1.5 artifacts.")

    for filename in ("dev_queries.jsonl", "dev_qrels.tsv"):
        expected = split_manifest.get("files", {}).get(filename, {})
        path = split_dir / filename
        if not path.is_file() or sha256_file(path) != expected.get("sha256"):
            raise ValueError(f"Development split hash mismatch for {filename}.")

    query_records = _read_jsonl_objects(split_dir / "dev_queries.jsonl")
    expected_fields = {"query_id", "type", "duplicate_group_id"}
    if any(set(record) != expected_fields for record in query_records):
        raise ValueError("Development query split has unexpected fields.")
    dev_ids = [str(record["query_id"]) for record in query_records]
    if len(dev_ids) != len(set(dev_ids)):
        raise ValueError("Development split contains duplicate query IDs.")

    dev_qrels = load_qrels(split_dir / "dev_qrels.tsv")
    if set(dev_qrels) != set(dev_ids):
        raise ValueError("Development qrels do not exactly cover development queries.")

    all_queries = source.primary_queries + source.secondary_queries
    query_lookup = {query.query_id: query for query in all_queries}
    missing_ids = sorted(set(dev_ids) - set(query_lookup))
    if missing_ids:
        raise ValueError(f"Unknown development query IDs: {missing_ids[:10]}")
    type_by_id = {str(record["query_id"]): str(record["type"]) for record in query_records}
    if any(query_lookup[query_id].query_type != type_by_id[query_id] for query_id in dev_ids):
        raise ValueError("Development query types do not match source artifacts.")

    source_qrels = {**source.primary_qrels, **source.secondary_qrels}
    if any(dev_qrels[query_id] != source_qrels[query_id] for query_id in dev_ids):
        raise ValueError("Development qrels differ from source qrels.")
    corpus_ids = {document.doc_id for document in source.corpus}
    orphan_docs = {
        doc_id
        for query_id in dev_ids
        for doc_id in dev_qrels[query_id]
        if doc_id not in corpus_ids
    }
    if orphan_docs:
        raise ValueError(f"Development qrels reference missing documents: {sorted(orphan_docs)[:10]}")

    selected_ids = dev_ids[:query_limit] if query_limit is not None else dev_ids
    return DevelopmentInputs(
        corpus=source.corpus,
        queries=tuple(query_lookup[query_id] for query_id in selected_ids),
        qrels={query_id: set(dev_qrels[query_id]) for query_id in selected_ids},
        source_manifest=source.manifest,
        split_manifest=split_manifest,
        corpus_sha256=sha256_file(data_dir / "corpus.jsonl"),
        split_manifest_sha256=sha256_file(split_manifest_path),
        full_development_count=len(dev_ids),
    )


