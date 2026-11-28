"""Guard Phase 1 compatibility without loading models or source data."""

from __future__ import annotations

from support_rag.core.config import (
    DENSE_MODEL_ID,
    DENSE_MODEL_REVISION,
    DENSE_MODEL_SHA256,
    OnlineSettings,
    ROOT,
)
from support_rag.core.io import write_json_atomic, write_jsonl_atomic
from support_rag.core.models import Document, RetrievalHit, SearchHit, SearchOutput
from support_rag.services.retrieval import SearchHit as ServiceSearchHit
from support_rag.services.retrieval import SearchOutput as ServiceSearchOutput
from support_rag.services.resources import OnlineSettings as ServiceOnlineSettings
from support_rag.retrieval.bm25 import Document as OldDocument
from support_rag.retrieval.bm25 import RetrievalHit as OldRetrievalHit
from support_rag.retrieval.dense import pooling_metadata, validate_local_checkpoint


def test_shared_models_and_dense_helpers_keep_legacy_imports() -> None:
    assert OldDocument is Document
    assert OldRetrievalHit is RetrievalHit
    assert ServiceSearchHit is SearchHit
    assert ServiceSearchOutput is SearchOutput
    assert ServiceOnlineSettings is OnlineSettings


def test_pinned_dense_configuration_and_default_paths() -> None:
    assert DENSE_MODEL_ID == "intfloat/multilingual-e5-small"
    assert DENSE_MODEL_REVISION == "614241f622f53c4eeff9890bdc4f31cfecc418b3"
    assert DENSE_MODEL_SHA256 == "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477"
    settings = OnlineSettings()
    assert settings.data_dir == ROOT / "data/datasets/csconda/processed"
    assert settings.dense_model_dir == ROOT / "data/runtime/models/multilingual-e5-small"
    assert settings.reranker_model_dir == ROOT / "data/runtime/models/reranker"


def test_shared_writers_preserve_artifact_bytes(tmp_path) -> None:
    json_path = tmp_path / "metrics.json"
    jsonl_path = tmp_path / "results.jsonl"
    write_json_atomic(json_path, {"b": "Tiếng Việt", "a": 1})
    write_jsonl_atomic(jsonl_path, [{"b": "Tiếng Việt", "a": 1}])
    assert json_path.read_bytes() == '{\n  "a": 1,\n  "b": "Tiếng Việt"\n}\n'.encode("utf-8")
    assert jsonl_path.read_bytes() == '{"b":"Tiếng Việt","a":1}\n'.encode("utf-8")


def test_pooling_metadata_shape_is_unchanged() -> None:
    class Pooling:
        def get_config_dict(self) -> dict[str, bool]:
            return {"pooling_mode_mean_tokens": True, "pooling_mode_cls_token": False}

    assert pooling_metadata([Pooling()]) == {
        "module": f"{Pooling.__module__}.Pooling",
        "enabled_modes": ["mean_tokens"],
    }
