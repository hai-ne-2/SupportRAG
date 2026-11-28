"""Configuration shared by the dense baseline and online service."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

DENSE_MODEL_ID = "intfloat/multilingual-e5-small"
DENSE_MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DENSE_MODEL_SHA256 = "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477"


def load_project_env(path: Path | None = None) -> None:
    """Nạp các biến cấu hình cho phép từ .env; môi trường process được ưu tiên."""
    source = ROOT / ".env" if path is None else Path(path)
    if not source.is_file():
        return
    allowed = {"GROQ_API_KEY", "SUPPORTRAG_ALLOW_KB_TO_GROQ",
               "SUPPORTRAG_LLM_PROVIDER", "SUPPORTRAG_GROQ_MODEL",
               "SUPPORTRAG_GROQ_TIMEOUT_SECONDS", "SUPPORTRAG_KB_ID",
               "SUPPORTRAG_KB_ROOT", "SUPPORTRAG_UPLOAD_ROOT",
               "SUPPORTRAG_DATABASE_URL"}
    for raw in source.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = (part.strip() for part in line.split("=", 1))
        if name not in allowed or name in os.environ:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ[name] = value


@dataclass(frozen=True)
class OnlineSettings:
    data_dir: Path = ROOT / "data/datasets/csconda/processed"
    embedding_cache_dir: Path = ROOT / "data/runtime/cache/embeddings"
    dense_metadata_path: Path = ROOT / "data/experiments/results/dense_baseline/metadata.json"
    dense_model_dir: Path = ROOT / "data/runtime/models/multilingual-e5-small"
    reranker_model_dir: Path = ROOT / "data/runtime/models/reranker"
    torch_threads: int = 4
    dense_batch_size: int = 8
    reranker_batch_size: int = 8
    reranker_max_length: int = 512
