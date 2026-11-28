"""Tính metrics v1.0 từ Top-5 rankings M8 đã lưu, không chạy inference."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from support_rag.core.io import sha256_file, write_json_atomic  # noqa: E402
from support_rag.evaluation.answer.meeting_dataset import (  # noqa: E402
    load_meeting_cases, validate_meeting_cases,
)
from support_rag.evaluation.retrieval.meeting_benchmark import METHODS  # noqa: E402
from support_rag.evaluation.retrieval.meeting_metrics import summarize_meeting_method  # noqa: E402


def reaggregate(cases_path: Path, dataset_manifest_path: Path, rankings_dir: Path,
                kb_root: Path, documents_dir: Path) -> dict:
    """Xác minh provenance và mọi ranking trước khi lọc theo cohort."""
    manifest = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))
    cases, digest = load_meeting_cases(cases_path)
    if (manifest["cases_sha256"] != digest or manifest["cases_file"] != cases_path.name
            or sha256_file(cases_path.parent / "cases.jsonl") != manifest["historical_fixture_sha256"]
            or manifest["questions"] != 145 or manifest["answerable"] != 127):
        raise ValueError("Manifest v1.0 không khớp fixture.")
    if Counter(case["category"] for case in cases) != manifest["category_counts"]:
        raise ValueError("Phân bố category không khớp manifest.")
    chunks = [json.loads(line) for line in (kb_root / "meeting_full/chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    if (sha256_file(kb_root / "meeting_full/manifest.json") != manifest["kb_manifest_sha256"]
            or len(chunks) != 228):
        raise ValueError("KB không khớp bản v1.0.")
    validate_meeting_cases(cases, chunks, documents_dir,
                           expected_categories=manifest["category_counts"],
                           expected_count=145, expected_answerable=127)
    historical = json.loads((rankings_dir / "metadata.json").read_text(encoding="utf-8"))
    if (historical["fixture_sha256"] != manifest["historical_fixture_sha256"]
            or historical["kb_manifest_sha256"] != manifest["kb_manifest_sha256"]
            or historical["top_k"] != 5 or historical["answerable_queries"] != 130):
        raise ValueError("Metadata rankings M8 không khớp dữ liệu v1.0.")
    answerable = {case["query_id"]: case for case in cases if case["answerable"]}
    corpus = {chunk["chunk_id"]: chunk for chunk in chunks}
    rows = [json.loads(line) for line in (rankings_dir / "per_query.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) != 520:
        raise ValueError("Thiếu ranking M8 gốc.")
    selected = {method: [] for method in METHODS}
    seen: set[tuple[str, str]] = set()
    all_seen: set[tuple[str, str]] = set()
    for row in rows:
        method, query_id = row["method"], row["query_id"]
        if method not in METHODS or (method, query_id) in all_seen:
            raise ValueError("Method/query trùng hoặc không hợp lệ trong rankings.")
        all_seen.add((method, query_id))
        if query_id not in answerable:
            continue
        case = answerable[query_id]
        hits = row["hits"]
        ranked_ids = [hit["chunk_id"] for hit in hits]
        if (row["error"] is not None or row["question"] != case["question"]
                or row["category"] != case["category"] or len(hits) != 5
                or len(set(ranked_ids)) != 5
                or not isinstance(row["retrieval_time_ms"], (int, float))
                or not math.isfinite(row["retrieval_time_ms"]) or row["retrieval_time_ms"] < 0):
            raise ValueError(f"Ranking không hợp lệ: {method}/{query_id}")
        for rank, hit in enumerate(hits, 1):
            chunk = corpus.get(hit["chunk_id"])
            if (chunk is None or hit["rank"] != rank or hit["source_path"] != chunk["source_path"]
                    or hit["document_id"] != chunk["document_id"]
                    or hit["grade"] != case["relevance"].get(hit["chunk_id"], 0)
                    or not isinstance(hit["score"], (int, float)) or not math.isfinite(hit["score"])):
                raise ValueError(f"Hit không khớp qrels/corpus: {method}/{query_id}/{rank}")
        seen.add((method, query_id))
        selected[method].append({"query_id": query_id, "ranked_ids": ranked_ids,
                                 "retrieval_time_ms": row["retrieval_time_ms"]})
    expected = {(method, query_id) for method in METHODS for query_id in answerable}
    if seen != expected:
        raise ValueError("Rankings không đủ cho mọi method và câu answerable trong cohort.")
    return {method: summarize_meeting_method(cases, selected[method], set(corpus)) for method in METHODS}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    base = ROOT / "data/datasets/meeting_full"
    parser.add_argument("--cases", type=Path, default=base / "evaluation/cases_v1_145.jsonl")
    parser.add_argument("--manifest", type=Path, default=base / "evaluation/manifest_v1_145.json")
    parser.add_argument("--rankings-dir", type=Path, default=ROOT / "data/experiments/results/meeting_full_retrieval")
    parser.add_argument("--kb-root", type=Path, default=ROOT / "data/runtime/knowledge_bases")
    parser.add_argument("--documents-dir", type=Path, default=base / "documents")
    parser.add_argument("--output", type=Path, default=ROOT / "data/experiments/results/meeting_full_retrieval_v1_145/metrics.json")
    args = parser.parse_args()
    metrics = reaggregate(args.cases, args.manifest, args.rankings_dir, args.kb_root, args.documents_dir)
    if args.output.exists():
        if json.loads(args.output.read_text(encoding="utf-8")) != metrics:
            raise FileExistsError("Metrics đã tồn tại với nội dung khác.")
    else:
        write_json_atomic(args.output, metrics)
    provenance = {
        "dataset_id": "meeting_full_v1_145",
        "cases_sha256": sha256_file(args.cases),
        "dataset_manifest_sha256": sha256_file(args.manifest),
        "historical_rankings_sha256": sha256_file(args.rankings_dir / "per_query.jsonl"),
        "historical_metadata_sha256": sha256_file(args.rankings_dir / "metadata.json"),
        "method": "Filter saved Top-5 rankings by cohort IDs, then use summarize_meeting_method unchanged",
        "answerable_queries": 127,
        "unanswerable_excluded": 18,
        "inference_calls": 0,
    }
    metadata_path = args.output.with_name("metadata.json")
    if metadata_path.exists():
        if json.loads(metadata_path.read_text(encoding="utf-8")) != provenance:
            raise FileExistsError("Provenance đã tồn tại với nội dung khác.")
    else:
        write_json_atomic(metadata_path, provenance)
    for method, value in metrics.items():
        print(method, value["overall"], value["retrieval_latency_ms"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
