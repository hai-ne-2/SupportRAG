"""Recursive chunking trên văn bản giả lập, không tải model hoặc dữ liệu gated."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest

from support_rag.ingestion.chunking import (
    ChunkingConfig,
    chunk_document,
    chunk_documents,
    count_e5_tokens,
    load_e5_tokenizer,
)
from support_rag.ingestion.document_loader import DocumentFormat, ExtractedText, SourceDocument


class FakeTokenizer:
    is_fast = True
    model_max_length = 512

    def __call__(self, text: str, **kwargs: Any) -> dict[str, Any]:
        offsets = [(match.start(), match.end()) for match in re.finditer(r"\w+|[^\w\s]", text)]
        result: dict[str, Any] = {"input_ids": list(range(len(offsets) + (2 if kwargs.get("add_special_tokens") else 0)))}
        if kwargs.get("return_offsets_mapping"):
            result["offset_mapping"] = offsets
        return result


def document(text: str, *, fmt: DocumentFormat = "txt") -> SourceDocument:
    return SourceDocument(
        relative_path=f"tai_lieu.{fmt}", format=fmt, size_bytes=len(text.encode()),
        sha256=hashlib.sha256(text.encode()).hexdigest(),
        text_units=(ExtractedText(text, None),),
    )


def reconstructed(chunks: tuple, original: str) -> str:
    """Bỏ phần overlap để kiểm tra toàn bộ ký tự nguồn vẫn được phủ kín."""
    return chunks[0].text + "".join(original[chunks[i - 1].char_end:chunk.char_end] for i, chunk in enumerate(chunks) if i)


def test_vietnamese_short_document_stays_one_chunk() -> None:
    text = "Khách hàng có thể yêu cầu đổi sản phẩm trong bảy ngày.\n"
    chunks = chunk_document(document(text), FakeTokenizer())
    assert len(chunks) == 1
    assert chunks[0].text == text
    assert chunks[0].source_path == "tai_lieu.txt"
    assert chunks[0].page_start is chunks[0].page_end is None
    assert chunks[0].page_numbers == ()
    assert chunks[0].token_count == count_e5_tokens(text, FakeTokenizer())


def test_markdown_prefers_heading_boundary() -> None:
    text = (
        "# Mục một\nNội dung đầu giải thích điều kiện áp dụng rất rõ ràng.\n\n"
        "# Mục hai\nNội dung sau giải thích thời hạn xử lý cụ thể.\n"
    )
    chunks = chunk_document(document(text, fmt="md"), FakeTokenizer(), ChunkingConfig(18, 0))
    assert len(chunks) >= 2
    assert any(chunk.text.startswith("# Mục hai") for chunk in chunks[1:])
    assert reconstructed(chunks, text) == text


def test_long_paragraph_and_long_sentence_fall_back_to_tokens() -> None:
    text = " ".join(f"điều{i}" for i in range(70)) + "."
    chunks = chunk_document(document(text), FakeTokenizer(), ChunkingConfig(20, 0))
    assert len(chunks) >= 3
    assert all(chunk.token_count <= 20 and chunk.text.strip() for chunk in chunks)
    assert reconstructed(chunks, text) == text


def test_paragraph_boundary_and_overlap_are_bounded() -> None:
    text = (
        "Điều kiện một gồm hóa đơn và tem nhãn.\n\n"
        "Điều kiện hai yêu cầu sản phẩm nguyên vẹn.\n\n"
        "Điều kiện ba yêu cầu còn thời hạn."
    )
    chunks = chunk_document(document(text), FakeTokenizer(), ChunkingConfig(18, 4))
    assert len(chunks) >= 2
    assert any(chunk.overlap_tokens > 0 for chunk in chunks[1:])
    assert all(chunk.overlap_tokens <= 4 for chunk in chunks)
    assert all(chunk.token_count <= 18 for chunk in chunks)
    assert reconstructed(chunks, text) == text
    assert len({(chunk.char_start, chunk.char_end) for chunk in chunks}) == len(chunks)


def test_short_chunks_do_not_repeat_entire_previous_chunk() -> None:
    text = "Một.\n\nHai.\n\n" + " ".join(f"từ{i}" for i in range(40))
    chunks = chunk_document(document(text), FakeTokenizer(), ChunkingConfig(12, 8))
    assert all(chunk.char_end > chunks[index - 1].char_end for index, chunk in enumerate(chunks) if index)
    assert all(chunk.overlap_tokens <= 8 for chunk in chunks)
    assert reconstructed(chunks, text) == text


def test_pdf_related_content_can_cross_pages_with_exact_metadata() -> None:
    source = SourceDocument(
        relative_path="bao_hanh.pdf", format="pdf", size_bytes=0, sha256="fixture",
        text_units=(
            ExtractedText("Điều kiện bảo hành gồm:", 1),
            ExtractedText("- Sản phẩm còn thời hạn bảo hành.\n- Lỗi từ nhà sản xuất.", 2),
        ),
    )
    chunks = chunk_document(source, FakeTokenizer(), ChunkingConfig(80, 8))
    assert len(chunks) == 1
    assert chunks[0].text == source.text_units[0].text + "\n" + source.text_units[1].text
    assert (chunks[0].page_start, chunks[0].page_end) == (1, 2)
    assert chunks[0].page_numbers == (1, 2)


def test_pdf_page_numbers_follow_actual_span_not_chunk_index() -> None:
    source = SourceDocument(
        relative_path="dai.pdf", format="pdf", size_bytes=0, sha256="fixture",
        text_units=(
            ExtractedText(" ".join(f"đầu{i}" for i in range(35)), 1),
            ExtractedText(" ".join(f"cuối{i}" for i in range(35)), 2),
        ),
    )
    chunks = chunk_document(source, FakeTokenizer(), ChunkingConfig(20, 3))
    assert len(chunks) >= 4
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 2
    assert all(
        chunk.page_start is not None and chunk.page_end is not None
        and 1 <= chunk.page_start <= chunk.page_end <= 2 for chunk in chunks
    )
    joined = source.text_units[0].text + "\n" + source.text_units[1].text
    assert reconstructed(chunks, joined) == joined


def test_pdf_blank_page_is_not_claimed_as_evidence() -> None:
    source = SourceDocument(
        relative_path="ba_trang.pdf", format="pdf", size_bytes=0, sha256="fixture",
        text_units=(
            ExtractedText("Điều kiện gồm:", 1),
            ExtractedText("   ", 2),
            ExtractedText("- Còn thời hạn bảo hành.", 3),
        ),
    )
    (chunk,) = chunk_document(source, FakeTokenizer())
    assert (chunk.page_start, chunk.page_end) == (1, 3)
    assert chunk.page_numbers == (1, 3)
    assert chunk.text == "Điều kiện gồm:\n   \n- Còn thời hạn bảo hành."


def test_chunk_size_includes_prefix_and_special_tokens() -> None:
    tokenizer = FakeTokenizer()
    text = "một hai ba bốn năm sáu bảy tám chín mười"
    chunks = chunk_document(document(text), tokenizer, ChunkingConfig(8, 1))
    assert len(chunks) > 1
    assert all(chunk.token_count == count_e5_tokens(chunk.text, tokenizer) <= 8 for chunk in chunks)
    assert reconstructed(chunks, text) == text


def test_determinism_and_invalid_configuration() -> None:
    tokenizer = FakeTokenizer()
    source = document(" ".join("thông tin tiếng Việt" for _ in range(30)))
    config = ChunkingConfig(24, 4)
    assert chunk_document(source, tokenizer, config) == chunk_document(source, tokenizer, config)
    for invalid in (ChunkingConfig(0, 0), ChunkingConfig(8, 8), ChunkingConfig(513, 0)):
        with pytest.raises(ValueError, match="Cấu hình"):
            chunk_document(source, tokenizer, invalid)


def test_multiple_documents_preserve_loader_order_and_reset_index() -> None:
    tokenizer = FakeTokenizer()
    first, second = document("Tài liệu thứ nhất."), document("Tài liệu thứ hai.")
    chunks = chunk_documents((first, second), tokenizer)
    assert [chunk.text for chunk in chunks] == ["Tài liệu thứ nhất.", "Tài liệu thứ hai."]
    assert [chunk.chunk_index for chunk in chunks] == [0, 0]


def test_load_real_tokenizer_requires_local_checkpoint(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Local model directory"):
        load_e5_tokenizer(tmp_path / "missing")
