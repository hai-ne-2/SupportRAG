"""Chia tài liệu theo cấu trúc, dùng token budget thực của E5."""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence

from support_rag.core.config import DENSE_MODEL_ID, DENSE_MODEL_REVISION, DENSE_MODEL_SHA256, OnlineSettings
from support_rag.ingestion.document_loader import SourceDocument
from support_rag.retrieval.dense import PASSAGE_PREFIX, validate_local_checkpoint


@dataclass(frozen=True)
class ChunkingConfig:
    """chunk_size gồm prefix E5 và special tokens; overlap là token nội dung tối đa."""

    chunk_size: int = 256
    chunk_overlap: int = 32


@dataclass(frozen=True)
class Chunk:
    """Một khoảng trong văn bản đã trích xuất, chưa có ID corpus."""

    source_path: str
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    page_start: int | None
    page_end: int | None
    page_numbers: tuple[int, ...]
    token_count: int
    overlap_tokens: int


class OffsetTokenizer(Protocol):
    is_fast: bool
    model_max_length: int

    def __call__(self, text: str, **kwargs: Any) -> dict[str, Any]: ...


def load_e5_tokenizer(model_dir: Path | None = None) -> OffsetTokenizer:
    """Nạp tokenizer từ checkpoint E5 đã pin; không nạp model hoặc truy cập mạng."""
    from transformers import AutoTokenizer

    directory = model_dir or OnlineSettings().dense_model_dir
    validate_local_checkpoint(directory, expected_sha256=DENSE_MODEL_SHA256)
    sentence_config = json.loads((directory / "sentence_bert_config.json").read_text(encoding="utf-8"))
    tokenizer_config = json.loads((directory / "tokenizer_config.json").read_text(encoding="utf-8"))
    tokenizer = AutoTokenizer.from_pretrained(
        str(directory), local_files_only=True, use_fast=True, trust_remote_code=False
    )
    if (
        not tokenizer.is_fast
        or not isinstance(tokenizer.model_max_length, int)
        or tokenizer.model_max_length != sentence_config.get("max_seq_length")
        or tokenizer.model_max_length != tokenizer_config.get("model_max_length")
    ):
        raise ValueError(f"Tokenizer local không khớp giới hạn E5 {DENSE_MODEL_ID}@{DENSE_MODEL_REVISION}.")
    return tokenizer


def count_e5_tokens(text: str, tokenizer: OffsetTokenizer) -> int:
    """Đếm đúng input_ids của chuỗi mà Dense sẽ encode."""
    encoded = tokenizer(PASSAGE_PREFIX + text, add_special_tokens=True, truncation=False)
    return len(encoded["input_ids"])


def _offsets(text: str, tokenizer: OffsetTokenizer) -> list[tuple[int, int]]:
    encoded = tokenizer(
        text, add_special_tokens=False, truncation=False, return_offsets_mapping=True
    )
    offsets = [(int(start), int(end)) for start, end in encoded["offset_mapping"] if end > start]
    if any(start < 0 or end > len(text) for start, end in offsets):
        raise ValueError("Tokenizer trả offset ngoài văn bản nguồn.")
    return offsets


def _source_text(document: SourceDocument) -> tuple[str, tuple[tuple[int, int, int], ...]]:
    """Ghép trang bằng một newline; span từng trang không bao gồm newline thêm vào."""
    parts: list[str] = []
    page_spans: list[tuple[int, int, int]] = []
    cursor = 0
    for index, unit in enumerate(document.text_units):
        if index:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(unit.text)
        cursor += len(unit.text)
        if unit.page_number is not None and unit.text.strip():
            page_spans.append((start, cursor, unit.page_number))
    text = "".join(parts)
    if not text.strip():
        raise ValueError(f"Tài liệu không có text để chia đoạn: {document.relative_path}")
    return text, tuple(page_spans)


def _boundaries(
    text: str, start: int, end: int, level: int,
    document_format: str, page_spans: tuple[tuple[int, int, int], ...],
) -> list[int]:
    section = text[start:end]
    if level == 0:
        if document_format == "md":
            positions = [start + match.start() for match in re.finditer(r"(?m)^#{1,6}[ \t]+\S", section)]
        elif document_format == "pdf":
            positions = [page_start for page_start, _, _ in page_spans]
        else:
            positions = []
    elif level == 1:
        positions = [start + match.end() for match in re.finditer(r"\r?\n[ \t]*\r?\n", section)]
    else:
        positions = [
            start + match.end()
            for match in re.finditer(r"(?<=[.!?。！？])(?:[ \t]+|\r?\n)", section)
        ]
    return sorted({position for position in positions if start < position < end})


def _split_tokenwise(
    text: str, start: int, end: int, tokenizer: OffsetTokenizer, config: ChunkingConfig
) -> list[tuple[int, int]]:
    """Chỉ cắt tại offset token; lát cắt Python vẫn giữ nguyên mọi ký tự xen giữa."""
    ends = sorted({start + offset_end for _, offset_end in _offsets(text[start:end], tokenizer)} | {end})
    spans: list[tuple[int, int]] = []
    cursor = start
    while cursor < end:
        low, high = bisect_right(ends, cursor), len(ends) - 1
        chosen: int | None = None
        while low <= high:
            middle = (low + high) // 2
            candidate = ends[middle]
            if count_e5_tokens(text[cursor:candidate], tokenizer) <= config.chunk_size:
                chosen = candidate
                low = middle + 1
            else:
                high = middle - 1
        if chosen is None:
            raise ValueError("chunk_size quá nhỏ cho một token nội dung cùng prefix E5.")
        spans.append((cursor, chosen))
        cursor = chosen
    return spans


def _split_recursive(
    text: str, start: int, end: int, level: int,
    tokenizer: OffsetTokenizer, config: ChunkingConfig,
    document_format: str, page_spans: tuple[tuple[int, int, int], ...],
) -> list[tuple[int, int]]:
    if count_e5_tokens(text[start:end], tokenizer) <= config.chunk_size:
        return [(start, end)]
    if level == 3:
        return _split_tokenwise(text, start, end, tokenizer, config)
    points = [start, *_boundaries(text, start, end, level, document_format, page_spans), end]
    if len(points) == 2:
        return _split_recursive(text, start, end, level + 1, tokenizer, config, document_format, page_spans)

    result: list[tuple[int, int]] = []
    group_start: int | None = None
    group_end = start
    for part_start, part_end in zip(points, points[1:]):
        if group_start is not None and count_e5_tokens(text[group_start:part_end], tokenizer) <= config.chunk_size:
            group_end = part_end
            continue
        if group_start is not None:
            result.append((group_start, group_end))
            group_start = None
        if count_e5_tokens(text[part_start:part_end], tokenizer) <= config.chunk_size:
            group_start, group_end = part_start, part_end
        else:
            result.extend(
                _split_recursive(text, part_start, part_end, level + 1, tokenizer, config, document_format, page_spans)
            )
    if group_start is not None:
        result.append((group_start, group_end))
    return result


def _merge_blank_spans(
    text: str, spans: list[tuple[int, int]], tokenizer: OffsetTokenizer, config: ChunkingConfig
) -> list[tuple[int, int]]:
    """Giữ whitespace nguồn nhưng không tạo chunk chỉ chứa whitespace."""
    merged = spans.copy()
    index = 0
    while index < len(merged):
        start, end = merged[index]
        if text[start:end].strip():
            index += 1
            continue
        if index > 0 and count_e5_tokens(text[merged[index - 1][0]:end], tokenizer) <= config.chunk_size:
            merged[index - 1] = (merged[index - 1][0], end)
            merged.pop(index)
        elif index + 1 < len(merged) and count_e5_tokens(text[start:merged[index + 1][1]], tokenizer) <= config.chunk_size:
            merged[index + 1] = (start, merged[index + 1][1])
            merged.pop(index)
        else:
            raise ValueError("Không thể giữ khoảng trắng nguồn trong giới hạn chunk_size.")
    return merged


def _page_range(
    start: int, end: int, page_spans: tuple[tuple[int, int, int], ...]
) -> tuple[int | None, int | None, tuple[int, ...]]:
    pages = [
        number for page_start, page_end, number in page_spans
        if page_start < page_end and start < page_end and end > page_start
    ]
    return (min(pages), max(pages), tuple(pages)) if pages else (None, None, ())


def chunk_document(
    document: SourceDocument, tokenizer: OffsetTokenizer,
    config: ChunkingConfig = ChunkingConfig(),
) -> tuple[Chunk, ...]:
    """Ưu tiên section → paragraph → sentence → token; overlap không làm mất text."""
    if not getattr(tokenizer, "is_fast", False):
        raise ValueError("Chunker cần fast tokenizer để lấy offset chính xác.")
    model_limit = getattr(tokenizer, "model_max_length", None)
    if (
        not isinstance(config.chunk_size, int) or isinstance(config.chunk_size, bool)
        or not isinstance(config.chunk_overlap, int) or isinstance(config.chunk_overlap, bool)
        or config.chunk_size <= 0 or not 0 <= config.chunk_overlap < config.chunk_size
        or not isinstance(model_limit, int) or config.chunk_size > model_limit
        or count_e5_tokens("", tokenizer) >= config.chunk_size
    ):
        raise ValueError("Cấu hình chunk_size/chunk_overlap không hợp lệ cho tokenizer E5.")

    text, page_spans = _source_text(document)
    base = _merge_blank_spans(
        text,
        _split_recursive(text, 0, len(text), 0, tokenizer, config, document.format, page_spans),
        tokenizer, config,
    )
    if not base or base[0][0] != 0 or base[-1][1] != len(text) or any(left[1] != right[0] for left, right in zip(base, base[1:])):
        raise AssertionError("Các chunk cơ sở không phủ kín văn bản đã trích xuất.")

    chunks: list[Chunk] = []
    previous_start = previous_end = 0
    for index, (base_start, base_end) in enumerate(base):
        start = base_start
        if index and config.chunk_overlap:
            previous_text = text[previous_start:previous_end]
            offsets = _offsets(previous_text, tokenizer)
            maximum = min(config.chunk_overlap, len(offsets) // 2)
            for token_count in range(maximum, 0, -1):
                proposed_start = previous_start + offsets[-token_count][0]
                actual_overlap = len(tokenizer(
                    text[proposed_start:base_start], add_special_tokens=False, truncation=False
                )["input_ids"])
                if (
                    proposed_start < base_start
                    and actual_overlap <= config.chunk_overlap
                    and count_e5_tokens(text[proposed_start:base_end], tokenizer) <= config.chunk_size
                ):
                    start = proposed_start
                    break
        chunk_text = text[start:base_end]
        if not chunk_text.strip():
            raise AssertionError("Chunk rỗng sau khi chia đoạn.")
        tokens = count_e5_tokens(chunk_text, tokenizer)
        if tokens > config.chunk_size:
            raise AssertionError("Chunk vượt token budget E5.")
        page_start, page_end, page_numbers = _page_range(start, base_end, page_spans)
        chunks.append(
            Chunk(
                source_path=document.relative_path,
                chunk_index=index,
                text=chunk_text,
                char_start=start,
                char_end=base_end,
                page_start=page_start,
                page_end=page_end,
                page_numbers=page_numbers,
                token_count=tokens,
                overlap_tokens=len(tokenizer(text[start:base_start], add_special_tokens=False, truncation=False)["input_ids"]),
            )
        )
        previous_start, previous_end = start, base_end
    return tuple(chunks)


def chunk_documents(
    documents: Sequence[SourceDocument], tokenizer: OffsetTokenizer,
    config: ChunkingConfig = ChunkingConfig(),
) -> tuple[Chunk, ...]:
    """Giữ thứ tự tài liệu từ loader và đánh số chunk riêng trong từng file."""
    return tuple(
        chunk
        for document in documents
        for chunk in chunk_document(document, tokenizer, config)
    )
