"""Kiểm tra fixture meeting_full synthetic mà không cần model hay API."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path


DATASETS = Path(__file__).resolve().parents[1] / "data/datasets"
FULL = DATASETS / "meeting_full"
FIRST_FIVE_SHA256 = {
    "2026-09-01_hop_khoi_dong.md": "9eefb0cd169b4723cf9713c18329dba5c4b86cbcaf7b38783f12fb6c19dc365a",
    "2026-09-05_chot_co_so_du_lieu.md": "b9d19879f5b59da0f87b498af6851c2a12f1c4aeaa6947de9594b39738451684",
    "2026-09-12_phat_hien_connection_pool.md": "4ddda0b0affac720a2e63779a7ab88caf796146fadbd529e06ccf032e2c4c7cd",
    "2026-09-15_phe_duyet_pgbouncer.md": "728c3eb703e016b12bbca884cad076858b3b33e6fe333f3abb9522108181bbcc",
    "2026-09-20_danh_gia_sau_trien_khai.md": "606701b1b536eb293d8f44ac5276eb7390edbdc02de793c8b5ab46978392f5ae",
}


def test_meeting_full_documents_are_distinct_and_keep_first_five_originals() -> None:
    documents = sorted((FULL / "documents").glob("*.md"))
    assert len(documents) == 30 and len(FIRST_FIVE_SHA256) == 5
    assert {
        name: hashlib.sha256((FULL / "documents" / name).read_bytes()).hexdigest()
        for name in FIRST_FIVE_SHA256
    } == FIRST_FIVE_SHA256
    assert len({hashlib.sha256(path.read_bytes()).hexdigest() for path in documents}) == 30
    assert not (FULL / "documents" / "ground_truth_timeline.md").exists()
    assert (FULL / "ground_truth_timeline.md").is_file()

    dates: set[str] = set()
    for path in documents:
        body = path.read_text(encoding="utf-8")
        match = re.search(r"\*\*Ngày họp:\*\* (\d{2})/(\d{2})/(\d{4})", body)
        assert match is not None
        day, month, year = match.groups()
        date = f"{year}-{month}-{day}"
        assert path.name.startswith(date + "_") and date not in dates
        dates.add(date)
        assert 1000 <= len(body.split()) <= 1500
        assert "Transcript hoàn toàn giả lập" in body
        assert "## Nội dung thảo luận" in body and "## Kết luận" in body
        assert all(f"{speaker}:" in body for speaker in ("Minh", "Huy", "Lan", "Nam", "An"))


def test_meeting_full_ground_truth_quotes_are_in_source_transcripts() -> None:
    lines = (FULL / "ground_truth_timeline.md").read_text(encoding="utf-8").splitlines()
    rows = [line for line in lines if line.startswith("| 2026-")]
    assert len(rows) == 86
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split(" | ")]
        assert len(cells) == 7
        source = FULL / "documents" / cells[5]
        assert source.is_file()
        assert cells[6] in source.read_text(encoding="utf-8")
