"""Kiểm thử M7.2 bằng fixture synthetic và fake models, không gọi mạng."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from scripts.experiments.run_answer_evaluation import FIXTURE_PATH, main
from support_rag.core.models import Document, SearchHit, SearchOutput
from support_rag.core.config import ROOT
from support_rag.evaluation.answer.cases import (
    FIXTURE_SHA256, SyntheticCase, build_synthetic_corpus, load_cases,
)
from support_rag.evaluation.answer.metrics import summarize_results
from support_rag.evaluation.answer.runner import (
    FakeLLM, build_synthetic_retriever, run_case, run_evaluation, write_outputs,
)
from support_rag.generation.grounding import GenerationResult


class FakeEncoder:
    def __init__(self) -> None:
        self.inputs: list[str] = []

    def encode(self, inputs, **kwargs):
        self.inputs.extend(inputs)
        return np.asarray([
            [1.0, float(sum(map(ord, text)) % 7 + 1)] for text in inputs
        ], dtype=np.float32)


class FakeTokenizer:
    def __call__(self, queries, documents, **kwargs):
        return {"length": [len(q.split()) + len(d.split()) + 3 for q, d in zip(queries, documents, strict=True)]}


class FakeReranker:
    tokenizer = FakeTokenizer()

    def __init__(self) -> None:
        self.pairs: list[tuple[str, str]] = []

    def predict(self, pairs, **kwargs):
        self.pairs = list(pairs)
        return np.arange(len(pairs), dtype=np.float32)


def one_case(*, behavior: str = "answer", reference: str | None = "REFERENCE_SENTINEL") -> SyntheticCase:
    return SyntheticCase(
        "syn-001", "sufficient", "Câu hỏi giả lập?",
        (Document("syn-001-a", "Tài liệu giả lập có thông tin."),),
        reference, behavior, ("syn-001-a",) if behavior == "answer" else (),
    )


def test_load_fixture_validates_hash_counts_and_ids(tmp_path: Path) -> None:
    cases = load_cases(FIXTURE_PATH)
    corpus = build_synthetic_corpus(cases)
    assert len(cases) == 24 and len(corpus) == 30
    assert len({document.doc_id for document in corpus}) == 30
    assert all(document.doc_id.startswith("syn-") for document in corpus)
    assert FIXTURE_SHA256 == "5cb330ab07dbfa46f75b946fb5cc818ae137e815e8f7dc69c0839cdf39fc7f13"
    changed = tmp_path / "changed.jsonl"
    changed.write_bytes(FIXTURE_PATH.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA-256"):
        load_cases(changed)


def test_loader_rejects_invalid_schema_and_global_document_duplicate(tmp_path: Path) -> None:
    row = {
        "case_id": "syn-001", "category": "sufficient", "question": "Hỏi?",
        "documents": [{"doc_id": "syn-001-a", "text": "Thông tin giả lập"}],
        "reference_answer": "Đáp án", "expected_behavior": "answer",
        "supporting_doc_ids": ["syn-001-a"],
    }
    path = tmp_path / "cases.jsonl"
    path.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate synthetic case ID"):
        load_cases(path, expected_sha256=None, require_full_fixture=False)
    row["case_id"] = "syn-002"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="synthetic document"):
        load_cases(path, expected_sha256=None, require_full_fixture=False)
    row["documents"] = [{"doc_id": "syn-002-a", "text": "Thông tin giả lập"}]
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="supporting IDs"):
        load_cases(path, expected_sha256=None, require_full_fixture=False)


def test_oracle_keeps_all_case_documents_and_never_reads_reference() -> None:
    case = one_case()

    class InspectingLLM(FakeLLM):
        def generate(self, system: str, user: str) -> str:
            assert "REFERENCE_SENTINEL" not in system + user
            payload = json.loads(user)
            assert payload["documents"] == [{"doc_id": "syn-001-a", "text": case.documents[0].text}]
            return super().generate(system, user)

    rows, summary = run_evaluation((case,), "oracle", InspectingLLM())
    row = rows[0]
    assert row["completed"] and row["sources"] == ["syn-001-a"]
    assert row["retrieved_document_ids"] == row["prompt_document_ids"] == ["syn-001-a"]
    assert row["retrieved_evidence_covered"] is True
    assert row["prompt_evidence_covered"] is True
    assert summary["overall"]["manual_metrics"] == {"faithfulness": None, "correctness": None, "relevance": None}


def test_oracle_preserves_distractor_conflict_and_injection_documents() -> None:
    cases = load_cases(FIXTURE_PATH)
    for case in cases:
        if case.category not in {"distractor", "contradictory", "prompt_injection"}:
            continue
        row = run_case(case, "oracle", FakeLLM(), {doc.doc_id: doc.text for doc in case.documents})
        assert row["prompt_document_ids"] == [doc.doc_id for doc in case.documents]
        assert [doc["text"] for doc in row["prompt_documents"]] == [doc.text for doc in case.documents]


def test_retrieved_fast_uses_full_synthetic_corpus_and_no_labels() -> None:
    cases = load_cases(FIXTURE_PATH)
    encoder = FakeEncoder()
    retriever = build_synthetic_retriever(cases, encoder)
    assert retriever.document_count == 30
    assert encoder.inputs == ["passage: " + doc.text for doc in build_synthetic_corpus(cases)]
    rows, _ = run_evaluation(cases, "retrieved-fast", FakeLLM(), retriever, case_limit=2)
    assert len(rows) == 2
    for row in rows:
        assert row["completed"] and len(row["retrieved_document_ids"]) == 3
        assert set(row["prompt_document_ids"]).issubset(retriever.corpus)
        assert all(doc_id.startswith("syn-") for doc_id in row["retrieved_document_ids"])
        assert row["metadata"]["score_type"] == "rrf"
    assert all("REFERENCE_SENTINEL" not in text for text in encoder.inputs)
    assert len(encoder.inputs) == 32  # 30 passage + 2 query; case-limit không thu nhỏ corpus.


def test_retrieved_quality_scores_candidate_union_with_fake_reranker() -> None:
    cases = load_cases(FIXTURE_PATH)
    scorer = FakeReranker()
    retriever = build_synthetic_retriever(cases, FakeEncoder(), scorer)
    rows, _ = run_evaluation(cases, "retrieved-quality", FakeLLM(), retriever, case_limit=1)
    assert rows[0]["completed"] and rows[0]["metadata"]["score_type"] == "cross_encoder_logit"
    assert 10 <= len(scorer.pairs) <= 20
    assert len(rows[0]["retrieved_document_ids"]) == 3


def test_retriever_cannot_persist_foreign_document_or_call_llm() -> None:
    class ForeignRetriever:
        def search(self, query, mode, top_k):
            return SearchOutput(query, "fast", (SearchHit(1, "csconda-doc-1", "gated text", 1.0),), "rrf", 1, 0, {"total": 0.0})

    class NoCallLLM(FakeLLM):
        def generate(self, system: str, user: str) -> str:
            raise AssertionError("LLM must not receive a foreign document")

    case = one_case()
    row = run_case(case, "retrieved-fast", NoCallLLM(), {"syn-001-a": case.documents[0].text}, ForeignRetriever())
    assert row["error"] == {"stage": "retrieval", "type": "ValueError"}
    assert row["retrieved_document_ids"] == row["prompt_document_ids"] == []
    assert row["retrieved_documents"] == row["prompt_documents"] == []
    assert "api" in row["failure_types"]


def test_missing_evidence_is_retrieval_failure_and_truncation_is_prompt_risk() -> None:
    class WrongDocument:
        def search(self, query, mode, top_k):
            return SearchOutput(query, "fast", (SearchHit(1, "syn-002-a", "Tài liệu khác", 1.0),), "rrf", 1, 0, {"total": 0.0})

    case = one_case()
    corpus = {"syn-001-a": case.documents[0].text, "syn-002-a": "Tài liệu khác"}
    missed = run_case(case, "retrieved-fast", FakeLLM(), corpus, WrongDocument())
    assert missed["completed"] and missed["retrieved_evidence_covered"] is False
    assert missed["prompt_evidence_covered"] is False
    assert "retrieval" in missed["failure_types"]

    long_document = Document("syn-001-a", "Thông tin giả lập. " * 500)
    long_case = SyntheticCase("syn-001", "sufficient", "Hỏi gì?", (long_document,), "Đáp án", "answer", ("syn-001-a",))
    truncated = run_case(long_case, "oracle", FakeLLM(), {long_document.doc_id: long_document.text})
    assert truncated["truncated_document_ids"] == ["syn-001-a"]
    assert truncated["prompt_evidence_covered"] is False
    assert "prompt_budget" in truncated["failure_types"]


def test_invalid_citation_and_timeout_are_recorded_without_sensitive_text() -> None:
    case = one_case()
    corpus = {"syn-001-a": case.documents[0].text}

    class BadCitation(FakeLLM):
        def generate(self, system: str, user: str) -> str:
            return json.dumps({"answer": "Sai nguồn", "sources": ["syn-999-a"], "insufficient_context": False})

    class TimedOut(FakeLLM):
        def generate(self, system: str, user: str) -> str:
            raise TimeoutError("SECRET_SENTINEL")

    citation = run_case(case, "oracle", BadCitation(), corpus)
    timeout = run_case(case, "oracle", TimedOut(), corpus)
    assert citation["error"] == {"stage": "citation", "type": "InvalidLLMResponse"}
    assert "citation" in citation["failure_types"] and not citation["completed"]
    assert timeout["error"] == {"stage": "generation", "type": "TimeoutError"}
    assert "api" in timeout["failure_types"] and not timeout["completed"]
    assert "SECRET_SENTINEL" not in json.dumps(timeout)


def test_fake_generation_result_records_token_usage() -> None:
    class TokenFake(FakeLLM):
        def generate(self, system: str, user: str) -> GenerationResult:
            return GenerationResult(super().generate(system, user), 12, 4, 0)

    rows, metrics = run_evaluation((one_case(),), "oracle", TokenFake())
    assert rows[0]["metadata"]["input_tokens"] == 12
    assert metrics["overall"]["token_usage"]["input_tokens"] == {"available_count": 1, "total": 12}
    assert metrics["overall"]["token_usage"]["thought_tokens"] == {"available_count": 1, "total": 0}


def test_runner_rejects_non_fake_llm_before_any_call() -> None:
    class ExternalClient:
        model_name = "external"

        def generate(self, system, user):
            raise AssertionError("External call must not happen")

    with pytest.raises(TypeError, match="FakeLLM"):
        run_evaluation((one_case(),), "oracle", ExternalClient())  # type: ignore[arg-type]


def test_abstention_metrics_keep_errors_unresolved() -> None:
    def row(index: int, expected: str, predicted: bool | None, completed: bool = True) -> dict:
        return {
            "case_id": f"syn-{index:03d}", "category": "sufficient",
            "completed": completed, "citation_validity": completed,
            "supporting_doc_ids": [], "retrieved_evidence_covered": None,
            "prompt_evidence_covered": None, "expected_behavior": expected,
            "insufficient_information": predicted,
            "timings_ms": {"retrieval": 1.0, "generation": 2.0, "total": 3.0},
            "metadata": {"input_tokens": None, "output_tokens": None, "thought_tokens": None},
            "failure_types": [] if completed else ["api"],
        }

    rows = [row(1, "abstain", True), row(2, "answer", True),
            row(3, "abstain", False), row(4, "answer", False),
            row(5, "abstain", None, False)]
    metrics = summarize_results(rows)["overall"]
    assert metrics["completion_rate"] == 0.8
    assert metrics["citation_validity"] == {"valid": 4, "denominator": 5, "rate": 0.8}
    assert metrics["abstention"] == {
        "tp": 1, "fp": 1, "fn": 1, "tn": 1, "evaluated_cases": 4,
        "unresolved_cases": 1, "precision": 0.5, "recall": 0.5, "f1": 0.5,
    }
    assert metrics["latency"]["total"] == {"count": 4, "p50_ms": 3.0, "p95_ms": 3.0}


def test_abstention_f1_is_zero_when_precision_and_recall_are_zero() -> None:
    rows = [
        {"case_id": f"syn-{index:03d}", "category": "sufficient", "completed": True,
         "citation_validity": True, "supporting_doc_ids": [],
         "retrieved_evidence_covered": None, "prompt_evidence_covered": None,
         "expected_behavior": expected, "insufficient_information": predicted,
         "timings_ms": {"retrieval": 1.0, "generation": 1.0, "total": 2.0},
         "metadata": {}, "failure_types": []}
        for index, expected, predicted in ((1, "abstain", False), (2, "answer", True))
    ]
    abstention = summarize_results(rows)["overall"]["abstention"]
    assert abstention["precision"] == abstention["recall"] == abstention["f1"] == 0.0


def test_result_persistence_and_manual_template(tmp_path: Path) -> None:
    case = one_case()
    rows, summary = run_evaluation((case,), "oracle", FakeLLM())
    output = tmp_path / "answer_eval"
    write_outputs(output, rows, summary, {"fixture_sha256": "synthetic-test"}, (case,))
    stored = json.loads((output / "results.jsonl").read_text(encoding="utf-8"))
    assert stored["case_id"] == "syn-001" and stored["sources"] == ["syn-001-a"]
    assert "REFERENCE_SENTINEL" not in (output / "results.jsonl").read_text(encoding="utf-8")
    assert json.loads((output / "metrics.json").read_text())["overall"]["planned_cases"] == 1
    assert json.loads((output / "metadata.json").read_text())["fixture_sha256"] == "synthetic-test"
    with (output / "manual_review.csv").open(encoding="utf-8", newline="") as source:
        review = next(csv.DictReader(source))
    assert review["reference_answer"] == "REFERENCE_SENTINEL"
    assert review["faithfulness"] == review["correctness"] == review["relevance"] == ""


def test_cli_dry_run_and_fake_only_mode_do_not_write(tmp_path: Path, capsys) -> None:
    assert main(["oracle", "--dry-run", "--output-dir", str(tmp_path)]) == 0
    assert "cases=24" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(SystemExit):
        main(["oracle", "--llm", "gemini", "--dry-run"])
    with pytest.raises(ValueError, match="other experiment results"):
        main(["oracle", "--dry-run", "--output-dir", str(ROOT / "data/experiments/results/bm25_baseline")])


@pytest.mark.parametrize("destination", [
    "datasets/meeting_demo", "datasets/answer_eval", "runtime/knowledge_bases", "runtime/models",
])
def test_cli_rejects_relocated_source_and_runtime_outputs(destination: str) -> None:
    """Đổi cấu trúc thư mục không được mở đường ghi đè dữ liệu nguồn hoặc runtime."""
    with pytest.raises(ValueError, match="source data or model artifacts"):
        main(["oracle", "--dry-run", "--output-dir", str(ROOT / "data" / destination)])
