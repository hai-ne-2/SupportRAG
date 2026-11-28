"""Kiểm tra loader bằng tài liệu giả lập nhỏ, không đọc corpus CSConDa."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from support_rag.ingestion.document_loader import (
    DocumentLoadError,
    ExtractedText,
    load_documents,
)


def write_pdf(path: Path, page_texts: tuple[str | None, ...]) -> bytes:
    """Tạo PDF text layer tối thiểu, không cần chương trình hay font ngoài."""
    writer = PdfWriter()
    for page_text in page_texts:
        page = writer.add_blank_page(width=300, height=300)
        if page_text is None:
            continue
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 200 Td ({page_text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = stream
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        )
                    }
                )
            }
        )
    buffer = BytesIO()
    writer.write(buffer)
    data = buffer.getvalue()
    path.write_bytes(data)
    return data


def test_txt_vietnamese_bom_and_metadata(tmp_path: Path) -> None:
    content = "Xin chào, đây là tài liệu tiếng Việt.\n"
    data = b"\xef\xbb\xbf" + content.encode("utf-8")
    (tmp_path / "ghi_chu.TXT").write_bytes(data)

    (document,) = load_documents(tmp_path)

    assert document.relative_path == "ghi_chu.TXT"
    assert document.format == "txt"
    assert document.size_bytes == len(data)
    assert document.sha256 == hashlib.sha256(data).hexdigest()
    assert document.text_units == (ExtractedText(content, None),)
    assert str(tmp_path) not in document.relative_path


def test_markdown_preserves_heading_and_relative_subdirectory(tmp_path: Path) -> None:
    folder = tmp_path / "huong_dan"
    folder.mkdir()
    content = "# Đổi trả\n\n## Điều kiện\nGiữ hóa đơn.\n"
    (folder / "chinh_sach.md").write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

    (document,) = load_documents(tmp_path)

    assert document.relative_path == "huong_dan/chinh_sach.md"
    assert document.format == "md"
    assert document.text_units == (ExtractedText(content, None),)


def test_pdf_keeps_page_numbers_including_blank_page(tmp_path: Path) -> None:
    data = write_pdf(tmp_path / "huong_dan.pdf", ("Page one", None, "Page three"))

    (document,) = load_documents(tmp_path)

    assert document.format == "pdf"
    assert document.size_bytes == len(data)
    assert document.sha256 == hashlib.sha256(data).hexdigest()
    assert [unit.page_number for unit in document.text_units] == [1, 2, 3]
    assert [unit.text.strip() for unit in document.text_units] == [
        "Page one", "", "Page three"
    ]


@pytest.mark.parametrize(
    ("filename", "data", "message"),
    [
        ("empty.txt", b"", "File rỗng"),
        ("spaces.md", b"  \n", "không có văn bản"),
        ("invalid.txt", b"\xff\xfe", "UTF-8"),
        ("broken.pdf", b"not a PDF", "Không trích xuất được PDF"),
    ],
)
def test_invalid_document_fails_clearly(
    tmp_path: Path, filename: str, data: bytes, message: str
) -> None:
    (tmp_path / filename).write_bytes(data)

    with pytest.raises(DocumentLoadError, match=message):
        load_documents(tmp_path)


def test_pdf_without_text_is_rejected(tmp_path: Path) -> None:
    write_pdf(tmp_path / "scan.pdf", (None, None))

    with pytest.raises(DocumentLoadError, match="không có text trích xuất được"):
        load_documents(tmp_path)


def test_order_is_stable_and_unrelated_files_are_ignored(tmp_path: Path) -> None:
    (tmp_path / "z.md").write_text("Z", encoding="utf-8")
    (tmp_path / "a.txt").write_text("A", encoding="utf-8")
    nested = tmp_path / "b"
    nested.mkdir()
    (nested / "x.txt").write_text("X", encoding="utf-8")
    (tmp_path / "ignore.csv").write_text("ignored", encoding="utf-8")

    first = load_documents(tmp_path)
    second = load_documents(tmp_path)

    assert [doc.relative_path for doc in first] == ["a.txt", "b/x.txt", "z.md"]
    assert first == second


def test_symlink_files_and_directories_are_not_followed(tmp_path: Path) -> None:
    (tmp_path / "real.txt").write_text("Được đọc", encoding="utf-8")
    (tmp_path / "linked.txt").symlink_to(tmp_path / "real.txt")
    external = tmp_path.parent / f"{tmp_path.name}-external"
    external.mkdir()
    (external / "secret.txt").write_text("Không được đọc", encoding="utf-8")
    (tmp_path / "linked_dir").symlink_to(external, target_is_directory=True)

    assert [doc.relative_path for doc in load_documents(tmp_path)] == ["real.txt"]
    with pytest.raises(ValueError, match="symlink"):
        load_documents(tmp_path / "linked_dir")


def test_max_file_size_and_input_validation(tmp_path: Path) -> None:
    (tmp_path / "large.txt").write_bytes(b"larger than limit")
    with pytest.raises(DocumentLoadError, match="vượt giới hạn"):
        load_documents(tmp_path, max_file_bytes=5)
    with pytest.raises(ValueError, match="max_file_bytes"):
        load_documents(tmp_path, max_file_bytes=0)
    with pytest.raises(ValueError, match="Thư mục đầu vào"):
        load_documents(tmp_path / "missing")
