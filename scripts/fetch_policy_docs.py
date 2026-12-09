#!/usr/bin/env python3
"""Tải văn bản QPPL từ Công báo điện tử Chính phủ và rút chữ sang Markdown.

Vì sao lấy bản `.doc` của Công báo chứ không lấy PDF:

  - PDF trên `datafiles.chinhphu.vn` phần lớn là **bản scan có ký số**. NĐ
    52/2024 rút được **0 ký tự**; TT 17/2024 có text layer nhưng sai bảng mã
    (font TCVN3 cũ) nên ra chuỗi rác kiểu "NGAN ILANG lu,t xudc".
  - Bản `.doc` cùng số hiệu trên Công báo là văn bản soạn thảo, Unicode sạch,
    rút chữ ra dùng được ngay — **không cần OCR**.

Đây là lý do `source_doc` của nhóm `phap_ly` trỏ tới tệp `.md` rút ra được,
không trỏ tới PDF. PDF vẫn tải kèm làm bản đối chiếu khi cần.

Chạy: .venv/bin/python scripts/fetch_policy_docs.py
"""

from __future__ import annotations

import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "policy_docs" / "phap_ly"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

#: slug đích → trang Công báo của văn bản
SOURCES: dict[str, str] = {
    "tt-17-2024-nhnn": "https://congbao.chinhphu.vn/van-ban/thong-tu-so-17-2024-tt-nhnn-42189.htm",
    "tt-40-2024-nhnn": "https://congbao.chinhphu.vn/van-ban/thong-tu-so-40-2024-tt-nhnn-42371/51059.htm",
    "nd-52-2024-cp": "https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-52-2024-nd-cp-41938.htm",
    # Văn bản mang mốc thời hạn tra soát/khiếu nại. NĐ 52 và TT 40 đều ủy dẫn
    # sang "quy định của NHNN về cung ứng dịch vụ thanh toán không dùng tiền mặt",
    # và đó chính là TT 15/2024 — không phải TT 17/2024 như tra cứu thứ cấp hay nói.
    "tt-15-2024-nhnn": "https://congbao.chinhphu.vn/van-ban/thong-tu-so-15-2024-tt-nhnn-42185.htm",
    # Bản hợp nhất TT 15/2024 + TT 30/2025 — bản đang có hiệu lực.
    "vbhn-26-nhnn-thanh-toan-khong-dung-tien-mat": "https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-26-vbhn-nhnn-46611.htm",
    # Bảo vệ dữ liệu cá nhân: NĐ 13/2023 hết hiệu lực 01/01/2026, thay bằng
    # Luật 91/2025/QH15 và nghị định hướng dẫn.
    "luat-91-2025-qh15-bvdlcn": "https://congbao.chinhphu.vn/van-ban/luat-so-91-2025-qh15-45578.htm",
    "nd-356-2025-cp": "https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-356-2025-nd-cp-468371.htm",
}


def get(url: str, timeout: int = 60) -> bytes:
    """Tải bằng curl thay vì urllib: urllib trong venv không có CA bundle của hệ thống."""
    out = subprocess.run(
        ["curl", "-sS", "--fail", "--max-time", str(timeout), "-L",
         "-A", UA, "-e", "https://congbao.chinhphu.vn/", url],
        capture_output=True, check=True,
    )
    return out.stdout


def doc_link(page_url: str) -> str | None:
    page = get(page_url, timeout=30).decode("utf-8", "ignore")
    links = [html.unescape(m) for m in re.findall(r'href="([^"]*cdnchinhphu\.vn[^"]*)"', page)]
    return next((u for u in links if ".doc" in u.lower()), None)


def to_text(doc_bytes: bytes) -> str:
    """Rút chữ khỏi .doc bằng textutil (có sẵn trên macOS)."""
    with tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as fh:
        fh.write(doc_bytes)
        tmp = fh.name
    try:
        out = subprocess.run(
            ["textutil", "-convert", "txt", "-encoding", "UTF-8", "-stdout", tmp],
            capture_output=True, check=True,
        )
        return out.stdout.decode("utf-8", "ignore")
    finally:
        Path(tmp).unlink(missing_ok=True)


def tidy(raw: str) -> str:
    """Gộp dòng gãy, bỏ dòng trắng thừa, giữ nguyên câu chữ."""
    lines = [ln.rstrip() for ln in raw.replace("\r\n", "\n").split("\n")]
    out: list[str] = []
    for ln in lines:
        if not ln.strip():
            if out and out[-1] != "":
                out.append("")
            continue
        out.append(re.sub(r"[ \t]+", " ", ln).strip())
    return "\n".join(out).strip() + "\n"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    failed = []
    for slug, page in SOURCES.items():
        try:
            link = doc_link(page)
            if not link:
                print(f"❌ {slug}: không tìm thấy bản .doc trên trang Công báo", file=sys.stderr)
                failed.append(slug)
                continue
            text = tidy(to_text(get(link)))
            if len(text) < 5000:
                print(f"❌ {slug}: rút được {len(text)} ký tự — quá ngắn, nghi rút hỏng", file=sys.stderr)
                failed.append(slug)
                continue
            target = OUT / f"{slug}.md"
            target.write_text(text, encoding="utf-8")
            dieu = len(re.findall(r"^Điều \d+\.", text, re.M))
            print(f"✅ {slug}.md · {len(text):,} ký tự · {dieu} điều · nguồn: {page}")
        except Exception as exc:  # noqa: BLE001 — báo rõ rồi đi tiếp văn bản khác
            print(f"❌ {slug}: {exc}", file=sys.stderr)
            failed.append(slug)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
