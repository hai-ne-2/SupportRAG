"""Tính các chỉ số tự động; không suy diễn chất lượng ngữ nghĩa từ Fake LLM."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _percentile(values: list[float], percent: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent / 100
    lower = int(position)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[min(lower + 1, len(ordered) - 1)] * weight


def _summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    completed = [row for row in rows if row["completed"]]
    valid_citations = sum(row["citation_validity"] is True for row in rows)
    evidence = [row for row in rows if row["supporting_doc_ids"]]
    retrieved_covered = sum(row["retrieved_evidence_covered"] is True for row in evidence)
    prompt_covered = sum(row["prompt_evidence_covered"] is True for row in evidence)

    tp = fp = fn = tn = 0
    for row in completed:
        actual = row["expected_behavior"] == "abstain"
        predicted = row["insufficient_information"] is True
        if actual and predicted:
            tp += 1
        elif not actual and predicted:
            fp += 1
        elif actual:
            fn += 1
        else:
            tn += 1
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    if precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)

    latency: dict[str, dict[str, float | int | None]] = {}
    for key in ("retrieval", "generation", "total"):
        values = [float(row["timings_ms"][key]) for row in completed]
        latency[key] = {"count": len(values), "p50_ms": _percentile(values, 50), "p95_ms": _percentile(values, 95)}
    token_usage: dict[str, dict[str, int]] = {}
    for key in ("input_tokens", "output_tokens", "thought_tokens"):
        values = [row["metadata"].get(key) for row in completed]
        available = [value for value in values if isinstance(value, int) and not isinstance(value, bool)]
        token_usage[key] = {"available_count": len(available), "total": sum(available)}
    return {
        "planned_cases": total,
        "completed_cases": len(completed),
        "completion_rate": _ratio(len(completed), total),
        "citation_validity": {"valid": valid_citations, "denominator": total, "rate": _ratio(valid_citations, total)},
        "abstention": {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "evaluated_cases": len(completed), "unresolved_cases": total - len(completed),
            "precision": precision, "recall": recall, "f1": f1,
        },
        "evidence_coverage": {
            "eligible_cases": len(evidence),
            "retrieved_full_count": retrieved_covered,
            "retrieved_full_rate": _ratio(retrieved_covered, len(evidence)),
            "prompt_full_count": prompt_covered,
            "prompt_full_rate": _ratio(prompt_covered, len(evidence)),
        },
        "failure_counts": dict(Counter(kind for row in rows for kind in row["failure_types"])),
        "latency": latency,
        "token_usage": token_usage,
        "manual_metrics": {"faithfulness": None, "correctness": None, "relevance": None},
    }


def summarize_results(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Báo mẫu số toàn bộ và theo category, kể cả các ca lỗi."""
    if len({row["case_id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate case IDs in answer evaluation results.")
    categories = sorted({row["category"] for row in rows})
    return {
        "overall": _summarize(rows),
        "by_category": {
            category: _summarize([row for row in rows if row["category"] == category])
            for category in categories
        },
        "note": "Fake LLM scores are pipeline diagnostics, not Gemini quality estimates.",
    }
