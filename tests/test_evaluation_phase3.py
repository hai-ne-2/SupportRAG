"""Kiểm tra ranh giới giữa Retrieval và Evaluation."""

from __future__ import annotations

import ast
from pathlib import Path

def test_retrieval_package_contains_only_runtime_algorithms() -> None:
    root = Path(__file__).resolve().parents[1] / "support_rag" / "retrieval"
    assert {path.name for path in root.glob("*.py")} == {
        "__init__.py",
        "bm25.py",
        "preprocessing.py",
        "dense.py",
        "embedding_cache.py",
        "fusion.py",
        "reranker.py",
    }


def test_production_modules_do_not_import_evaluation_or_scripts() -> None:
    root = Path(__file__).resolve().parents[1] / "support_rag"
    modules = (
        "retrieval/bm25.py", "retrieval/preprocessing.py", "retrieval/dense.py",
        "retrieval/embedding_cache.py", "retrieval/fusion.py", "retrieval/reranker.py",
        "services/retrieval.py", "services/resources.py", "services/answer.py",
        "generation/grounding.py", "generation/groq_client.py",
        "api/app.py", "api/schemas.py",
    )
    for filename in modules:
        tree = ast.parse((root / filename).read_text(encoding="utf-8"))
        imports = [
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        ]
        assert not any(
            name.startswith(("support_rag.evaluation", "scripts.")) for name in imports
        ), filename
