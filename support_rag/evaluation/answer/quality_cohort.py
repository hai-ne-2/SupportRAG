"""Đóng băng cohort chất lượng chỉ gồm các câu có đủ hai response hợp lệ."""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from support_rag.core.io import sha256_file
from support_rag.evaluation.answer.full_run import FullMeetingRunStore
from support_rag.evaluation.answer.manual_review import _write_bytes_once, export_review_batch
from support_rag.evaluation.answer.meeting_runner import METHODS


EXCLUDED_QUERY_IDS = frozenset({"mf-082", "mf-106", "mf-112", "mf-138", "mf-149"})
COHORT_ID = "quality_145_v1"


def _write_unchanged(path: Path, content: bytes) -> None:
    """Xuất lại cùng nguồn là idempotent; nguồn khác không được ghi đè cohort."""
    if path.exists():
        if path.read_bytes() != content:
            raise FileExistsError(f"Cohort đã đóng băng với nội dung khác: {path.name}")
        return
    _write_bytes_once(path, content)


def build_quality_cohort(
    cases: Sequence[Mapping[str, Any]], fixture_path: Path,
    store: FullMeetingRunStore, output_dir: Path,
) -> dict[str, Any]:
    """Kiểm tra 300 kết quả gốc rồi tạo cohort 145 câu, không sửa attempt/result."""
    if (store.manifest.get("run_id") != "full_v3_groq20b"
            or len(cases) != 150 or len({case["query_id"] for case in cases}) != 150
            or not EXCLUDED_QUERY_IDS <= {case["query_id"] for case in cases}
            or sha256_file(fixture_path) != store.manifest["fixture_sha256"]):
        raise ValueError("Fixture 150 câu hoặc hash không khớp manifest gốc.")
    state = store.inspect(cases)
    if (state["saved_pairs"] != 300 or state["pending_pairs"] != 0
            or state["completed"] != 295):
        raise ValueError("Run gốc cần đúng 295/300 completed, không có cặp chưa thử.")

    included = []
    excluded = []
    pair_sources = []
    for case in cases:
        query_id = case["query_id"]
        rows = {}
        for method in METHODS:
            history = store.history(method, query_id)
            if not history:
                raise ValueError(f"Thiếu kết quả: {method}/{query_id}")
            marker, row = history[-1]
            if (row.get("question") != case["question"]
                    or row.get("category") != case["category"]
                    or row.get("answerable") != case["answerable"]):
                raise ValueError(f"Kết quả khác fixture: {method}/{query_id}")
            path = store._paths(method, query_id, marker["attempt"])[1]
            rows[method] = (marker, row, path)

        statuses = {method: rows[method][1]["status"] for method in METHODS}
        for method in METHODS:
            row = rows[method][1]
            if (row["status"] == "completed" and
                    (not isinstance(row.get("generated_answer"), str)
                     or not row["generated_answer"].strip()
                     or row.get("citation_id_validity") is not True)):
                raise ValueError(f"Response completed không hợp lệ: {method}/{query_id}")
        if query_id in EXCLUDED_QUERY_IDS:
            if sorted(statuses.values()) != ["completed", "generation_error"]:
                raise ValueError(f"Lý do loại câu đã đổi: {query_id}")
            failed_method = next(method for method in METHODS
                                 if statuses[method] != "completed")
            failed_row = rows[failed_method][1]
            if (failed_row.get("error") or {}).get("type") != "LLMUnavailable":
                raise ValueError(f"Loại lỗi của câu bị loại đã đổi: {query_id}")
            excluded.append({
                "query_id": query_id, "category": case["category"],
                "failed_method": failed_method,
                "status": failed_row["status"],
                "error_type": (failed_row.get("error") or {}).get("type"),
                "attempt": rows[failed_method][0]["attempt"],
                "source_results": {
                    method: {"attempt": rows[method][0]["attempt"],
                             "status": rows[method][1]["status"],
                             "result_path": rows[method][2].relative_to(store.directory).as_posix(),
                             "result_sha256": sha256_file(rows[method][2])}
                    for method in METHODS
                },
            })
            continue

        if any(status != "completed" for status in statuses.values()):
            raise ValueError(f"Cohort thiếu cặp completed: {query_id}")
        included.append(query_id)
        for method in METHODS:
            marker, _, path = rows[method]
            pair_sources.append({
                "query_id": query_id, "method": method,
                "attempt": marker["attempt"],
                "result_path": path.relative_to(store.directory).as_posix(),
                "result_sha256": sha256_file(path),
            })

    if len(included) != 145 or len(excluded) != 5 or len(pair_sources) != 290:
        raise ValueError("Cohort không đúng 145 câu và 290 kết quả.")
    categories = dict(sorted(Counter(case["category"] for case in cases
                                     if case["query_id"] in included).items()))
    manifest = {
        "cohort_id": COHORT_ID,
        "source_run_id": store.manifest["run_id"],
        "model_name": store.manifest["model_name"],
        "top_k": store.manifest.get("top_k"),
        "source_manifest_sha256": sha256_file(store.directory / "manifest.json"),
        "fixture_sha256": sha256_file(fixture_path),
        "selection_rule": "exclude_five_questions_with_one_generation_error; require_both_methods_completed",
        "original": {"questions": 150, "pairs": 300, "completed": 295,
                     "success_rate": "295/300 (98.33%)"},
        "cohort": {"questions": 145, "pairs": 290,
                   "method_counts": {method: 145 for method in METHODS},
                   "category_counts": categories,
                   "query_ids": included},
        "excluded": excluded,
        "pair_sources": pair_sources,
        "interpretation": "290/290 là độ đầy đủ của cohort đã lọc, không phải tỷ lệ thành công của 300 cặp gốc. Việc loại lỗi Generation có thể tạo selection bias.",
    }

    # Tái sử dụng phiếu chấm theo batch để sau này import bằng CLI hiện có.
    exports = {}
    for batch_id in range(1, 16):
        index_path, scores_path = export_review_batch(cases, batch_id, store)
        exports[batch_id] = (index_path, scores_path)
    lines = ["# Quality cohort — 145 câu hỏi / 290 responses", "",
             "Nguồn: `full_v3_groq20b` (295/300 completed = 98,33%).",
             "Loại 5 câu do lỗi Generation: `mf-082`, `mf-106`, `mf-112`, `mf-138`, `mf-149`.",
             "Cohort có đủ 145 Hybrid và 145 Reranker; 290/290 không phải tỷ lệ thành công của run gốc.",
             "Việc loại những câu có lỗi Generation có thể gây selection bias.", "",
             "Chỉ chấm các ID bên dưới. Phiếu batch gốc vẫn chứa 5 câu bị loại; giữ điểm của chúng ở `not_evaluated`.",
             "Điền điểm trong `scores.json` của batch tương ứng rồi dùng CLI `import-scores` hiện có.",
             "Answer Correctness, Faithfulness và Citation Support chưa được tự động chấm.", ""]
    for batch_id in range(1, 16):
        # Chọn theo batch gốc: các ID bị loại tạo ra khoảng trống trong từng batch.
        selected = [case["query_id"] for case in cases[(batch_id - 1) * 10:batch_id * 10]
                    if case["query_id"] in included]
        index_path, scores_path = exports[batch_id]
        score_link = os.path.relpath(scores_path, output_dir)
        lines.extend([f"## Batch {batch_id:02d} — {len(selected)} câu", "",
                      f"[scores.json]({score_link})", ""])
        for query_id in selected:
            case_link = os.path.relpath(index_path.parent / f"{query_id}.md", output_dir)
            lines.append(f"- [{query_id}]({case_link})")
        lines.append("")
    encoded_manifest = (json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                   indent=2) + "\n").encode("utf-8")
    encoded_index = ("\n".join(lines) + "\n").encode("utf-8")
    _write_unchanged(output_dir / "index.md", encoded_index)
    _write_unchanged(output_dir / "manifest.json", encoded_manifest)
    return manifest
