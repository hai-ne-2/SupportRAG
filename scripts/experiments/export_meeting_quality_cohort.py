"""Xuất cohort 145 câu có đủ hai response từ full_v3_groq20b, không gọi LLM."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from support_rag.evaluation.answer.full_run import FullMeetingRunStore  # noqa: E402
from support_rag.evaluation.answer.meeting_dataset import load_meeting_cases  # noqa: E402
from support_rag.evaluation.answer.meeting_runner import FIXTURE_SHA256  # noqa: E402
from support_rag.evaluation.answer.quality_cohort import (  # noqa: E402
    COHORT_ID, build_quality_cohort,
)


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    run_dir = ROOT / "data/experiments/results/meeting_full_answer_full/full_v3_groq20b"
    fixture = ROOT / "data/datasets/meeting_full/evaluation/cases.jsonl"
    cases, digest = load_meeting_cases(fixture)
    if digest != FIXTURE_SHA256:
        raise ValueError("Fixture Meeting Full khác phiên bản đã đóng băng.")
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    store = FullMeetingRunStore(run_dir, manifest)
    cohort_dir = run_dir / "cohorts" / COHORT_ID
    cohort = build_quality_cohort(cases, fixture, store, cohort_dir)
    print(f"cohort={cohort_dir} questions={cohort['cohort']['questions']} "
          f"pairs={cohort['cohort']['pairs']} "
          f"hybrid={cohort['cohort']['method_counts']['hybrid']} "
          f"reranker={cohort['cohort']['method_counts']['reranker']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
