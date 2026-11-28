"""Nạp model local đã pin và cache embedding corpus một lần."""

from __future__ import annotations

import json
import os
import time
import importlib.metadata
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from support_rag.core.config import (
    DENSE_MODEL_ID,
    DENSE_MODEL_REVISION,
    DENSE_MODEL_SHA256,
    OnlineSettings,
    ROOT,
    load_project_env,
)
from support_rag.core.io import sha256_file
from support_rag.ingestion.artifacts import load_corpus
from support_rag.ingestion.knowledge_base import KB_ID_PATTERN, KnowledgeBase, load_knowledge_base
from support_rag.services.retrieval import (
    KB_METHODS, KnowledgeBaseRetrievalService, KnowledgeBaseSearchOutput, OnlineRetrievalService,
)
from support_rag.retrieval.bm25 import BM25Retriever
from support_rag.retrieval.dense import (
    PASSAGE_PREFIX,
    DenseRetriever,
    SentenceEncoder,
    encode_prefixed_texts,
    validate_embedding_matrix,
    pooling_metadata,
    validate_local_checkpoint as validate_dense_checkpoint,
)
from support_rag.retrieval.embedding_cache import EmbeddingCache, EmbeddingCacheEntry, embedding_cache_key
from support_rag.retrieval.preprocessing import unicode_punctuation_tokenize
from support_rag.retrieval.reranker import load_cross_encoder, validate_local_checkpoint


@dataclass(frozen=True)
class KnowledgeBaseEmbeddings:
    """Kết quả chuẩn bị vectors, kèm thời gian đo từng bước để phân biệt cold/warm."""

    entry: EmbeddingCacheEntry
    cache_hit: bool
    timings_seconds: dict[str, float]


def _kb_embedding_metadata(kb: KnowledgeBase, model_metadata: Mapping[str, Any], batch_size: int) -> dict[str, Any]:
    """Dùng cùng cache key cho bước tạo embeddings và bước search, không đổi schema M8.2b."""
    return {
        "format_version": 1, "scope": "knowledge_base", "kb_id": kb.kb_id,
        "model": dict(model_metadata), "embedding_dimension": model_metadata["embedding_dimension"],
        "corpus_sha256": kb.manifest["files"]["corpus.jsonl"]["sha256"],
        "ordered_doc_ids_sha256": embedding_cache_key({"doc_ids": [doc.doc_id for doc in kb.corpus]}),
        "passage_prefix": PASSAGE_PREFIX, "normalization": "L2", "dtype": "float32",
        "batch_size": batch_size, "embeddings_integrity": "sha256",
    }


def cache_knowledge_base_embeddings(
    kb_id: str,
    encoder_factory: Callable[[], SentenceEncoder],
    model_metadata: Mapping[str, Any],
    *,
    kb_root: Path = ROOT / "data/runtime/knowledge_bases",
    cache_root: Path = ROOT / "data/runtime/cache/knowledge_bases",
    batch_size: int = 8,
) -> KnowledgeBaseEmbeddings:
    """Nạp KB đã validation; chỉ tạo encoder khi cache miss, lỗi cache không tự ghi đè."""
    started = time.perf_counter()
    if type(batch_size) is not int or batch_size <= 0:
        raise ValueError("batch_size phải là số nguyên dương.")
    dimension = model_metadata.get("embedding_dimension")
    if type(dimension) is not int or dimension <= 0:
        raise ValueError("model_metadata phải có embedding_dimension hợp lệ.")
    for key in ("model_id", "model_revision", "model_safetensors_sha256"):
        if not isinstance(model_metadata.get(key), str) or not model_metadata[key]:
            raise ValueError(f"model_metadata thiếu {key}.")
    kb = load_knowledge_base(kb_id, kb_root)
    doc_ids = [doc.doc_id for doc in kb.corpus]
    metadata = _kb_embedding_metadata(kb, model_metadata, batch_size)
    kb_read_seconds = time.perf_counter() - started
    cache = EmbeddingCache(Path(cache_root) / kb.kb_id)
    loading = time.perf_counter()
    entry = cache.load(metadata, doc_ids)
    cache_read_seconds = time.perf_counter() - loading
    hit = entry is not None
    model_load_seconds = encode_seconds = cache_write_seconds = 0.0
    if entry is None:
        loading = time.perf_counter()
        encoder = encoder_factory()
        model_load_seconds = time.perf_counter() - loading
        encoding = time.perf_counter()
        matrix = encode_prefixed_texts(
            encoder, [doc.text for doc in kb.corpus], prefix=PASSAGE_PREFIX,
            batch_size=batch_size, show_progress_bar=False,
        )
        validate_embedding_matrix(
            matrix, expected_rows=len(doc_ids), expected_dimension=dimension, require_unit_norm=True,
        )
        encode_seconds = time.perf_counter() - encoding
        writing = time.perf_counter()
        entry = cache.save(metadata, doc_ids, matrix)
        cache_write_seconds = time.perf_counter() - writing
    return KnowledgeBaseEmbeddings(entry, hit, {
        "kb_validation": kb_read_seconds, "cache_load": cache_read_seconds,
        "model_load": model_load_seconds, "encode": encode_seconds,
        "cache_write": cache_write_seconds, "total": time.perf_counter() - started,
    })


def _local_e5_metadata(model_dir: Path, torch_threads: int) -> dict[str, Any]:
    """Kiểm chứng weights/config trước cache lookup, không nạp model khi cache hit."""
    checkpoint = validate_dense_checkpoint(model_dir, expected_sha256=DENSE_MODEL_SHA256)
    config = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
    sentence_config = json.loads((model_dir / "sentence_bert_config.json").read_text(encoding="utf-8"))
    pooling = json.loads((model_dir / "1_Pooling/config.json").read_text(encoding="utf-8"))
    dimension = pooling.get("word_embedding_dimension")
    if type(dimension) is not int or dimension <= 0 or dimension != config.get("hidden_size"):
        raise ValueError("Checkpoint E5 có embedding dimension không nhất quán.")
    length = sentence_config.get("max_seq_length")
    if type(length) is not int or length <= 0:
        raise ValueError("Checkpoint E5 thiếu max_seq_length hợp lệ.")
    return {
        "model_id": DENSE_MODEL_ID, "model_revision": DENSE_MODEL_REVISION,
        "model_safetensors_sha256": checkpoint["model_safetensors_sha256"],
        "checkpoint_files_sha256": {
            name: sha256_file(model_dir / name)
            for name in checkpoint["required_files_verified"] if name != "model.safetensors"
        },
        "embedding_dimension": dimension, "max_sequence_length": length,
        "pooling": pooling, "device": "cpu", "dtype": "float32",
        "torch_threads": torch_threads,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("torch", "sentence-transformers", "transformers", "tokenizers", "numpy")
        },
    }


def _load_local_e5(model_dir: Path, metadata: Mapping[str, Any]) -> SentenceEncoder:
    """Nạp checkpoint CPU offline và kiểm tra cấu hình thực tế trước khi encode."""
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(metadata["torch_threads"])
    encoder = SentenceTransformer(
        str(model_dir), device="cpu", trust_remote_code=False, local_files_only=True,
    )
    encoder.eval()
    if (
        int(encoder.get_embedding_dimension()) != metadata["embedding_dimension"]
        or encoder.max_seq_length != metadata["max_sequence_length"]
        or pooling_metadata(encoder)["enabled_modes"] != ["mean"]
        or str(next(encoder.parameters()).dtype) != "torch.float32"
    ):
        raise ValueError("E5 được nạp không khớp cấu hình embedding đã kiểm chứng.")
    return encoder


def prepare_knowledge_base_embeddings(
    kb_id: str,
    *,
    kb_root: Path = ROOT / "data/runtime/knowledge_bases",
    cache_root: Path = ROOT / "data/runtime/cache/knowledge_bases",
    model_dir: Path = OnlineSettings().dense_model_dir,
    batch_size: int = 8,
    torch_threads: int = 4,
) -> KnowledgeBaseEmbeddings:
    """Entry point E5 local cho CLI; không gọi CSConDa loader hoặc retriever."""
    started = time.perf_counter()
    if type(torch_threads) is not int or torch_threads <= 0:
        raise ValueError("torch_threads phải là số nguyên dương.")
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        os.environ[name] = "1"
    model_dir = Path(model_dir).expanduser().resolve()
    metadata = _local_e5_metadata(model_dir, torch_threads)
    verification_seconds = time.perf_counter() - started
    result = cache_knowledge_base_embeddings(
        kb_id, lambda: _load_local_e5(model_dir, metadata), metadata,
        kb_root=kb_root, cache_root=cache_root, batch_size=batch_size,
    )
    return KnowledgeBaseEmbeddings(result.entry, result.cache_hit, {
        **result.timings_seconds, "checkpoint_validation": verification_seconds,
        "total": time.perf_counter() - started,
    })


def load_knowledge_base_service(
    kb_id: str, *, method: str = "hybrid",
    kb_root: Path = ROOT / "data/runtime/knowledge_bases",
    cache_root: Path = ROOT / "data/runtime/cache/knowledge_bases",
    model_dir: Path = OnlineSettings().dense_model_dir,
    reranker_dir: Path = OnlineSettings().reranker_model_dir,
    batch_size: int = 8, torch_threads: int = 4,
    encoder: SentenceEncoder | None = None, reranker: Any = None,
) -> KnowledgeBaseRetrievalService:
    """Nạp một KB offline; có thể dùng lại model đã kiểm chứng trong cùng tiến trình."""
    if method not in KB_METHODS:
        raise ValueError(f"method phải thuộc {KB_METHODS}.")
    if type(batch_size) is not int or batch_size <= 0 or type(torch_threads) is not int or torch_threads <= 0:
        raise ValueError("batch_size và torch_threads phải là số nguyên dương.")
    kb = load_knowledge_base(kb_id, kb_root)
    bm25 = BM25Retriever(kb.corpus, tokenizer=unicode_punctuation_tokenize)
    if method == "bm25":
        return KnowledgeBaseRetrievalService(kb, bm25)
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        os.environ[name] = "1"
    model_dir = Path(model_dir).expanduser().resolve()
    model_metadata = _local_e5_metadata(model_dir, torch_threads)
    metadata = _kb_embedding_metadata(kb, model_metadata, batch_size)
    entry = EmbeddingCache(Path(cache_root) / kb.kb_id).load(metadata, [d.doc_id for d in kb.corpus])
    if entry is None:
        raise FileNotFoundError(
            f"Thiếu embedding cache tương thích cho KB {kb_id}; chạy scripts/encode_knowledge_base.py "
            "với cùng KB, checkpoint, batch size và torch threads trước."
        )
    if encoder is None:
        encoder = _load_local_e5(model_dir, model_metadata)
    dense = DenseRetriever(entry.doc_ids, entry.embeddings)
    if method == "reranker":
        reranker_dir = Path(reranker_dir).expanduser().resolve()
        validate_local_checkpoint(reranker_dir)
        if reranker is None:
            reranker = load_cross_encoder(reranker_dir, max_length=512, torch_threads=torch_threads)
    else:
        reranker = None
    return KnowledgeBaseRetrievalService(kb, bm25, dense, encoder, reranker)


class KnowledgeBaseNotFoundError(Exception):
    """KB được yêu cầu không có trong root đã cấu hình."""


class KnowledgeBaseServiceManager:
    """Giữ số KB hữu hạn; dùng lại model CPU và tuần tự hóa inference chia sẻ."""

    def __init__(
        self,
        *,
        kb_root: Path = ROOT / "data/runtime/knowledge_bases",
        max_cached_kbs: int = 2,
        loader: Callable[..., KnowledgeBaseRetrievalService] = load_knowledge_base_service,
        encoder: SentenceEncoder | None = None,
        reranker: Any = None,
    ) -> None:
        if type(max_cached_kbs) is not int or max_cached_kbs < 1:
            raise ValueError("max_cached_kbs phải là số nguyên dương.")
        self.kb_root = Path(kb_root)
        self.max_cached_kbs = max_cached_kbs
        self._loader = loader
        self._services: OrderedDict[str, KnowledgeBaseRetrievalService] = OrderedDict()
        self._encoder = encoder
        self._reranker = reranker
        self._lock = threading.RLock()

    def _get_service(self, kb_id: str, method: str) -> KnowledgeBaseRetrievalService:
        if not isinstance(kb_id, str) or not KB_ID_PATTERN.fullmatch(kb_id):
            raise ValueError("kb_id không hợp lệ.")
        if method not in KB_METHODS:
            raise ValueError("method không hợp lệ.")
        # Không đọc filesystem theo path do client điều khiển trước khi kiểm tra ID.
        if not (self.kb_root / kb_id).is_dir():
            raise KnowledgeBaseNotFoundError(kb_id)
        current = self._services.get(kb_id)
        if current is not None and (method == "bm25" or (
            current.dense is not None and (method != "reranker" or current.reranker is not None)
        )):
            self._services.move_to_end(kb_id)
            return current
        service = self._loader(
            kb_id, method=method, kb_root=self.kb_root,
            encoder=self._encoder, reranker=self._reranker,
        )
        if service.encoder is not None:
            self._encoder = service.encoder
        if service.reranker is not None:
            self._reranker = service.reranker
        self._services[kb_id] = service
        self._services.move_to_end(kb_id)
        if len(self._services) > self.max_cached_kbs:
            self._services.popitem(last=False)
        return service

    def search(self, kb_id: str, query: str, method: str = "hybrid", top_k: int = 5) -> KnowledgeBaseSearchOutput:
        """Khóa chung bảo vệ model dùng chung giữa các KB trong một worker CPU."""
        with self._lock:
            service = self._get_service(kb_id, method)
            return service.search(query, method, top_k)

    def prepare(self, kb_id: str, method: str = "reranker") -> KnowledgeBaseRetrievalService:
        """Kiểm chứng KB/cache và nạp model lúc startup, không chạy query inference."""
        with self._lock:
            return self._get_service(kb_id, method)

    def close(self) -> None:
        """Giải phóng tham chiếu KB/model khi FastAPI dừng."""
        with self._lock:
            self._services.clear()
            self._encoder = None
            self._reranker = None


def create_kb_manager(online_service: OnlineRetrievalService | None) -> KnowledgeBaseServiceManager:
    """KB-first nạp model local; chế độ cũ vẫn có thể chia sẻ model khi được inject."""
    load_project_env()
    kb_root = Path(os.environ.get("SUPPORTRAG_KB_ROOT", "data/runtime/knowledge_bases"))
    if not kb_root.is_absolute():
        kb_root = ROOT / kb_root
    return KnowledgeBaseServiceManager(
        kb_root=kb_root.resolve(),
        encoder=getattr(online_service, "encoder", None),
        reranker=getattr(online_service, "reranker", None),
    )


def load_online_service(settings: OnlineSettings | None = None) -> OnlineRetrievalService:
    """Từ chối startup nếu checkpoint hoặc cache corpus không khớp metadata."""
    options = settings or OnlineSettings()
    if options.torch_threads <= 0:
        raise ValueError("torch_threads must be positive.")
    # Ép chế độ offline dù tiến trình gọi chưa đặt biến môi trường.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_DATASETS_OFFLINE"] = "1"

    documents = load_corpus(options.data_dir / "corpus.jsonl")
    manifest = json.loads((options.data_dir / "manifest.json").read_text(encoding="utf-8"))
    corpus_sha256 = sha256_file(options.data_dir / "corpus.jsonl")
    if (
        len(documents) != 6986
        or manifest.get("counts", {}).get("documents") != len(documents)
        or manifest.get("files", {}).get("corpus.jsonl", {}).get("sha256") != corpus_sha256
    ):
        raise ValueError("Online corpus does not match the audited 6,986-document artifact.")

    validate_dense_checkpoint(options.dense_model_dir, expected_sha256=DENSE_MODEL_SHA256)
    validate_local_checkpoint(options.reranker_model_dir)
    dense_run = json.loads(options.dense_metadata_path.read_text(encoding="utf-8"))
    model_metadata = dense_run.get("model", {})
    cache_metadata = dense_run.get("cache", {}).get("compatibility_metadata", {})
    if (
        model_metadata.get("model_id") != DENSE_MODEL_ID
        or model_metadata.get("model_revision") != DENSE_MODEL_REVISION
        or model_metadata.get("model_safetensors_sha256") != DENSE_MODEL_SHA256
        or model_metadata.get("checkpoint_source") != "local"
        or cache_metadata.get("model_id") != DENSE_MODEL_ID
        or cache_metadata.get("model_revision") != DENSE_MODEL_REVISION
        or cache_metadata.get("model_safetensors_sha256") != DENSE_MODEL_SHA256
        or cache_metadata.get("corpus_sha256") != corpus_sha256
        or cache_metadata.get("passage_prefix") != PASSAGE_PREFIX
        or cache_metadata.get("normalization") != "L2"
        or cache_metadata.get("dtype") != "float32"
        or cache_metadata.get("pooling", {}).get("enabled_modes") != ["mean"]
    ):
        raise ValueError("Dense run/cache metadata is incompatible with pinned online retrieval.")

    doc_ids = [document.doc_id for document in documents]
    cache_entry = EmbeddingCache(options.embedding_cache_dir).load(cache_metadata, doc_ids)
    if cache_entry is None:
        raise FileNotFoundError("Validated corpus embeddings are missing; run the M3 cache preparation first.")

    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(options.torch_threads)
    encoder = SentenceTransformer(
        str(options.dense_model_dir),
        device="cpu",
        trust_remote_code=False,
        local_files_only=True,
    )
    encoder.eval()
    if (
        int(encoder.get_embedding_dimension()) != 384
        or str(next(encoder.parameters()).dtype) != "torch.float32"
        or pooling_metadata(encoder) != cache_metadata["pooling"]
    ):
        raise ValueError("Loaded E5 model does not match the validated embedding cache.")

    reranker = load_cross_encoder(
        options.reranker_model_dir,
        max_length=options.reranker_max_length,
        torch_threads=options.torch_threads,
    )
    bm25 = BM25Retriever(documents, tokenizer=unicode_punctuation_tokenize)
    dense = DenseRetriever(doc_ids, cache_entry.embeddings)
    return OnlineRetrievalService(
        documents,
        bm25,
        dense,
        encoder,
        reranker,
        dense_batch_size=options.dense_batch_size,
        reranker_batch_size=options.reranker_batch_size,
        reranker_max_length=options.reranker_max_length,
    )
