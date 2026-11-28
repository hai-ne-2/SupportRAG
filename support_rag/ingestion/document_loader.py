"""Đọc tài liệu cục bộ và giữ vị trí nguồn cho bước chia đoạn sau này."""

from __future__ import annotations

import hashlib
import io
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pypdf import PdfReader


DocumentFormat = Literal["pdf", "txt", "md"]
DEFAULT_MAX_FILE_BYTES = 20 * 1024 * 1024
FORMAT_BY_SUFFIX: dict[str, DocumentFormat] = {
    ".pdf": "pdf",
    ".txt": "txt",
    ".md": "md",
}


class DocumentLoadError(ValueError):
    """Một tài liệu nguồn không thể đọc hoặc không có văn bản dùng được."""


@dataclass(frozen=True)
class ExtractedText:
    """Văn bản gốc của một trang PDF hoặc toàn bộ file TXT/Markdown."""

    text: str
    page_number: int | None  # Trang PDF bắt đầu từ 1; TXT/Markdown không có trang.


@dataclass(frozen=True)
class SourceDocument:
    """Tài liệu đã trích xuất, chưa chia đoạn hoặc gán ID tìm kiếm."""

    relative_path: str
    format: DocumentFormat
    size_bytes: int
    sha256: str
    text_units: tuple[ExtractedText, ...]


def _read_file(path: Path, relative_path: str, max_file_bytes: int) -> bytes:
    """Đọc đúng một ảnh chụp byte để hash và trích xuất luôn khớp nhau."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise DocumentLoadError(f"Không phải file thông thường: {relative_path}")
            if info.st_size > max_file_bytes:
                raise DocumentLoadError(
                    f"File vượt giới hạn {max_file_bytes} byte: {relative_path}"
                )
            data = source.read(max_file_bytes + 1)
    except OSError as error:
        raise DocumentLoadError(f"Không đọc được file {relative_path}: {error.strerror or error}") from error
    if len(data) > max_file_bytes:
        raise DocumentLoadError(f"File vượt giới hạn {max_file_bytes} byte: {relative_path}")
    if not data:
        raise DocumentLoadError(f"File rỗng: {relative_path}")
    return data


def _extract_pdf(data: bytes, relative_path: str) -> tuple[ExtractedText, ...]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DocumentLoadError(f"PDF được mã hóa, chưa hỗ trợ: {relative_path}")
        pages = tuple(
            ExtractedText(text=page.extract_text() or "", page_number=number)
            for number, page in enumerate(reader.pages, start=1)
        )
    except DocumentLoadError:
        raise
    except Exception as error:
        raise DocumentLoadError(
            f"Không trích xuất được PDF {relative_path}: {type(error).__name__}: {error}"
        ) from error
    if not any(page.text.strip() for page in pages):
        raise DocumentLoadError(f"PDF không có text trích xuất được (không OCR): {relative_path}")
    return pages


def _extract_text(data: bytes, relative_path: str) -> tuple[ExtractedText, ...]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DocumentLoadError(f"File không phải UTF-8 hợp lệ: {relative_path}") from error
    if not text.strip():
        raise DocumentLoadError(f"File không có văn bản dùng được: {relative_path}")
    return (ExtractedText(text=text, page_number=None),)


def load_documents(
    input_dir: Path, *, max_file_bytes: int = DEFAULT_MAX_FILE_BYTES
) -> tuple[SourceDocument, ...]:
    """Duyệt đệ quy theo đường dẫn tương đối ổn định, bỏ qua symlink."""
    root = Path(input_dir)
    if max_file_bytes <= 0:
        raise ValueError("max_file_bytes phải lớn hơn 0.")
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Thư mục đầu vào không hợp lệ hoặc là symlink: {root}")

    paths: list[Path] = []
    for current_dir, subdirs, filenames in os.walk(root, followlinks=False):
        current = Path(current_dir)
        subdirs[:] = sorted(name for name in subdirs if not (current / name).is_symlink())
        for filename in filenames:
            path = current / filename
            if path.suffix.lower() in FORMAT_BY_SUFFIX and not path.is_symlink():
                paths.append(path)
    paths.sort(key=lambda path: path.relative_to(root).as_posix())

    documents: list[SourceDocument] = []
    for path in paths:
        relative_path = path.relative_to(root).as_posix()
        data = _read_file(path, relative_path, max_file_bytes)
        document_format = FORMAT_BY_SUFFIX[path.suffix.lower()]
        text_units = (
            _extract_pdf(data, relative_path)
            if document_format == "pdf"
            else _extract_text(data, relative_path)
        )
        documents.append(
            SourceDocument(
                relative_path=relative_path,
                format=document_format,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                text_units=text_units,
            )
        )
    return tuple(documents)
