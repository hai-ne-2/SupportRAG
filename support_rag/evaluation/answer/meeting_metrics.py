"""Chỉ số tự động của Meeting Full; điểm ngữ nghĩa luôn cần nhãn người chấm."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from support_rag.evaluation.answer.metrics import _percentile, _ratio


def summarize_meeting_answers(
    rows: Sequence[Mapping[str, Any]], *, planned_per_method: int | Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Tính mẫu số theo method, giữ ca lỗi ở tỷ lệ hoàn tất/citation."""
    if len({(row["retrieval_method"], row["query_id"]) for row in rows}) != len(rows):
        raise ValueError("Duplicate method/query results.")
    return {method: _summarize([row for row in rows if row["retrieval_method"] == method],
                               planned_per_method.get(method, 0) if isinstance(planned_per_method, Mapping)
                               else planned_per_method)
            for method in ("hybrid", "reranker")}


def _summarize(rows: Sequence[Mapping[str, Any]], planned: int | None) -> dict[str, Any]:
    planned = len(rows) if planned is None else planned
    if planned < len(rows):
        raise ValueError("Planned count nhỏ hơn saved rows.")
    completed = [row for row in rows if row["status"] == "completed"]
    valid = sum(row["citation_id_validity"] is True for row in rows)
    tp = fp = fn = tn = 0
    for row in completed:
        predicted = row["insufficient_information"] is True
        actual = not row["answerable"]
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
    f1 = (2 * precision * recall / (precision + recall)
          if precision is not None and recall is not None and precision + recall else
          0.0 if precision is not None and recall is not None else None)
    latency = {}
    for name in ("retrieval", "generation", "total"):
        values = [float(row["timings_ms"][name]) for row in completed
                  if row["timings_ms"].get(name) is not None]
        latency[name] = {"count": len(values), "p50_ms": _percentile(values, 50),
                         "p95_ms": _percentile(values, 95)}
    return {
        "planned": planned, "saved": len(rows), "completed": len(completed),
        "completion_rate": _ratio(len(completed), planned),
        "status_counts": {**dict(Counter(row["status"] for row in rows)),
                          "pending": planned - len(rows)},
        "citation_id_validity": {"valid": valid, "denominator": planned,
                                 "rate": _ratio(valid, planned)},
        "refusal": {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                    "evaluated": len(completed), "unresolved": planned - len(completed),
                    "precision": precision, "recall": recall, "f1": f1},
        "latency_ms": latency,
        "semantic": {"status": "not_evaluated", "answer_correctness": None,
                     "faithfulness": None, "citation_support": None},
    }


def summarize_manual_judgments(
    rows: Sequence[Mapping[str, Any]], judgments: Mapping[tuple[str, str], Mapping[str, Any]],
) -> dict[str, Any]:
    """Tính điểm chỉ từ nhãn người chấm; thiếu nhãn thì không công bố aggregate."""
    expected = {(row["retrieval_method"], row["query_id"]): row for row in rows}
    if not set(judgments) <= set(expected):
        raise ValueError("Manual judgment không thuộc run.")
    if len(judgments) != len(expected):
        return {"status": "not_evaluated", "judged": len(judgments), "required": len(expected),
                "answer_correctness": None, "faithfulness": None, "citation_support": None}
    correctness: list[float] = []
    faith_num = faith_den = citation_num = citation_den = 0
    for key, row in expected.items():
        judgment = judgments[key]
        score = judgment.get("correctness_0_2")
        if row["answerable"]:
            if type(score) is not int or score not in (0, 1, 2):
                raise ValueError("Answerable case cần correctness 0/1/2 của người chấm.")
            correctness.append(score / 2)
        if row["status"] == "completed" and not row["insufficient_information"]:
            for prefix in ("faithfulness", "citation_support"):
                numerator = judgment.get(prefix + "_supported")
                denominator = judgment.get(prefix + "_claims")
                if (type(numerator) is not int or type(denominator) is not int
                        or not 0 <= numerator <= denominator):
                    raise ValueError("Nhãn claim thủ công không hợp lệ.")
                if prefix == "faithfulness":
                    faith_num += numerator; faith_den += denominator
                else:
                    citation_num += numerator; citation_den += denominator
    return {"status": "evaluated", "judged": len(judgments), "required": len(expected),
            "answer_correctness": _ratio(sum(correctness), len(correctness)),
            "faithfulness": _ratio(faith_num, faith_den),
            "citation_support": _ratio(citation_num, citation_den)}
