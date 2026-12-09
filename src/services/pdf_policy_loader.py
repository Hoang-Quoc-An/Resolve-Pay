"""Loader trích xuất văn bản từ tài liệu PDF có Text Layer (Role 4 - RAG).

Đặc tả: docs/phan-cong-nang-cap-tro-ly-ai-rag.md & docs/03-ky-thuat/03-ai-rag-va-quan-sat.md.

Nguyên tắc an toàn & chống cạn kiệt tài nguyên (Resource & ReDoS Protection):
1. Chỉ nạp file PDF từ thư mục corpus tin cậy (data/policy_docs/ do quản trị cấu hình).
2. Không nhận PDF upload từ người dùng cuối, không thực thi mã / JavaScript nhúng, không kết nối mạng.
3. Kiểm tra Header `%PDF-` và giới hạn dung lượng tối đa (50MB), số trang tối đa (500 trang) để chống DoS / OOM / decompression bomb.
4. Thuật toán cắt đoạn tuyến tính O(N) theo dòng (Line-by-line Splitting) với maxsplit=2 — tối ưu tuyệt đối chu kỳ CPU và không dùng Lookahead Regex.
5. Chỉ chấp nhận PDF có text layer. File scan ảnh hoặc không có text sẽ bị bỏ qua và ghi log rõ ràng, không làm lỗi luồng build index.
6. Chunk ID sinh từ đường dẫn tương đối chuẩn hóa + số trang + vị trí section + mã băm 128-bit (32 hex characters) để triệt tiêu nguy cơ va chạm ID.
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

import pypdf

logger = logging.getLogger(__name__)

# Giới hạn an toàn tài nguyên
MAX_PDF_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_PDF_PAGES = 500  # 500 trang


class PdfError(Exception):
    """Lỗi cơ sở khi xử lý tài liệu PDF."""


class PdfInvalidError(PdfError):
    """File PDF không hợp lệ hoặc bị lỗi định dạng / hỏng hóc."""


class PdfNoTextLayerError(PdfError):
    """PDF không có text layer (file ảnh scan hoặc không thể trích xuất văn bản)."""


def compute_content_hash(text_or_bytes: str | bytes) -> str:
    """Tính mã SHA256 cho chuỗi hoặc byte dữ liệu để phục vụ kiểm tra incremental indexing."""
    if isinstance(text_or_bytes, str):
        data = text_or_bytes.encode("utf-8")
    else:
        data = text_or_bytes
    return hashlib.sha256(data).hexdigest()


def _sanitize_id(text: str) -> str:
    """Chuẩn hóa chuỗi tên file làm ID chunk an toàn, giữ nguyên thông tin thư mục con."""
    return re.sub(r"[^a-zA-Z0-9_\-]", "_", text).strip("_")


def _is_section_boundary_line(line: str) -> bool:
    """Kiểm tra xem 1 dòng văn bản có phải là mốc bắt đầu của một section mới hay không (O(1), 1 split duy nhất)."""
    stripped = line.strip()
    if not stripped:
        return False
    if stripped.startswith("## ") or stripped.startswith("# "):
        return True

    # Chỉ gọi split 1 lần duy nhất với maxsplit=2 để tối ưu hóa CPU và RAM
    words = stripped.split(maxsplit=2)
    if not words:
        return False

    first_word = words[0].lower()
    if first_word in ("điều", "dieu", "mục", "muc", "chương", "chuong", "khoản", "khoan"):
        if len(words) >= 2 and re.match(r"^[0-9IVXLCDM\.\-]+$", words[1], re.IGNORECASE):
            return True
    return False


def _split_page_into_sections(cleaned_page_text: str) -> list[str]:
    """Phân tách văn bản trang thành các section theo thuật toán tuyến tính O(N) không dùng Lookahead Regex."""
    lines = cleaned_page_text.splitlines()
    sections: list[str] = []
    current_lines: list[str] = []

    for line in lines:
        if _is_section_boundary_line(line) and current_lines:
            sections.append("\n".join(current_lines).strip())
            current_lines = [line]
        else:
            current_lines.append(line)

    if current_lines:
        sections.append("\n".join(current_lines).strip())

    return [s for s in sections if s] or [cleaned_page_text]


def extract_pdf_chunks(
    pdf_path: Path | str,
    base_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Trích xuất và cắt đoạn văn bản từ 1 file PDF có text layer theo cơ chế streaming trang và phân đoạn tuyến tính O(N).

    Args:
        pdf_path: Đường dẫn tới file PDF.
        base_dir: Thư mục gốc để tính đường dẫn tương đối (mặc định là parent dir hoặc policy_docs).

    Returns:
        Danh sách các dictionary chunk chứa đầy đủ metadata (source_doc, page, heading, content_hash...).

    Raises:
        PdfInvalidError: Nếu file không tồn tại, vượt quá kích thước an toàn hoặc không phải PDF hợp lệ.
        PdfNoTextLayerError: Nếu file không chứa text layer (file scan ảnh / rỗng).
    """
    path = Path(pdf_path).resolve()
    if not path.is_file():
        raise PdfInvalidError(f"File PDF không tồn tại: {pdf_path}")

    file_size = path.stat().st_size
    if file_size > MAX_PDF_FILE_SIZE_BYTES:
        raise PdfInvalidError(
            f"File PDF {path.name} ({file_size / 1024 / 1024:.1f}MB) vượt quá giới hạn an toàn {MAX_PDF_FILE_SIZE_BYTES / 1024 / 1024:.0f}MB"
        )

    # Kiểm tra header PDF cơ bản trước khi nạp parser
    try:
        with open(path, "rb") as f_head:
            header_sample = f_head.read(1024)
            if b"%PDF-" not in header_sample:
                raise PdfInvalidError(f"File {path.name} không có header định dạng PDF hợp lệ")
    except Exception as exc:
        raise PdfInvalidError(f"Không thể đọc header file {path.name}: {exc}") from exc

    # Đường dẫn tương đối chuẩn xác từ thư mục gốc
    if base_dir:
        try:
            rel_doc = str(path.relative_to(Path(base_dir).resolve()))
        except ValueError:
            rel_doc = path.name
    else:
        rel_doc = path.name

    clean_doc_path = _sanitize_id(rel_doc)

    try:
        with open(path, "rb") as stream:
            reader = pypdf.PdfReader(stream, strict=False)
            num_pages = len(reader.pages)

            if num_pages == 0:
                raise PdfNoTextLayerError(f"PDF {rel_doc} không có trang nào")

            total_extracted_chars = 0
            chunks: list[dict[str, Any]] = []

            # Xử lý streaming từng trang để tránh dồn toàn bộ nội dung PDF lớn vào bộ nhớ
            for page_idx in range(1, num_pages + 1):
                if page_idx > MAX_PDF_PAGES:
                    logger.warning(
                        "File PDF %s vượt quá giới hạn an toàn %d trang, dừng trích xuất các trang tiếp theo",
                        rel_doc,
                        MAX_PDF_PAGES,
                    )
                    break

                try:
                    page = reader.pages[page_idx - 1]
                    page_text = page.extract_text() or ""
                except Exception as exc:
                    logger.warning("Lỗi trích xuất trang %d của %s: %s", page_idx, rel_doc, exc)
                    page_text = ""

                cleaned = page_text.strip()
                if not cleaned:
                    continue

                total_extracted_chars += len(cleaned)

                # Phân tách các heading bên trong trang hiện tại bằng thuật toán tuyến tính O(N) (chống ReDoS)
                clean_sections = _split_page_into_sections(cleaned)

                for s_idx, sec in enumerate(clean_sections, start=1):
                    first_line = sec.split("\n")[0].strip()
                    heading_match = re.match(r"^(?:##\s+|#\s+)?(.{1,100})$", first_line)
                    heading = heading_match.group(1).strip() if heading_match else f"Trang {page_idx}"
                    if len(heading) > 100:
                        heading = f"{heading[:97]}..."

                    # Nhận diện clause_code (chỉ quét trên 1000 ký tự đầu để tối ưu tốc độ CPU)
                    clause_match = re.search(
                        r"(?:Mã tra cứu|Ma tra cuu|clause_code|Mã điều khoản|Ma dieu khoan):\s*`?([A-Z0-9\-_]+)`?",
                        sec[:1000],
                        re.IGNORECASE,
                    )
                    clause_code = clause_match.group(1) if clause_match else None

                    # Tính content hash 256-bit
                    sec_hash = compute_content_hash(sec)
                    # Chunk ID an toàn, chống va chạm 128-bit: đường dẫn tương đối + trang + section + 32-hex hash
                    chunk_id = f"pdf_{clean_doc_path}_p{page_idx}_s{s_idx}_{sec_hash[:32]}"

                    excerpt = sec.replace("\n", " ")
                    if len(excerpt) > 250:
                        excerpt = f"{excerpt[:247]}..."

                    chunks.append(
                        {
                            "chunk_id": chunk_id,
                            "source_doc": rel_doc,
                            "source_type": "pdf",
                            "page": page_idx,
                            "heading": heading,
                            "clause_code": clause_code,
                            "content_hash": sec_hash,
                            "body": sec,
                            "excerpt": excerpt,
                            "citation_customer": f"{heading} (Tài liệu {path.stem}, Trang {page_idx})",
                        }
                    )

    except (PdfNoTextLayerError, PdfInvalidError):
        raise
    except (MemoryError, RecursionError) as exc:
        raise PdfInvalidError(f"File PDF {rel_doc} vượt quá giới hạn tài nguyên hệ thống: {exc}") from exc
    except Exception as exc:
        raise PdfInvalidError(f"Không thể đọc file PDF {rel_doc}: {exc}") from exc

    # Kiểm tra text layer: nếu tổng ký tự trích xuất quá ít hoặc rỗng -> PDF scan không có OCR text layer
    if total_extracted_chars < 10 or not chunks:
        raise PdfNoTextLayerError(
            f"PDF {rel_doc} không có text layer hợp lệ (tổng số ký tự: {total_extracted_chars}). "
            f"Hệ thống chỉ hỗ trợ PDF có text layer sẵn, bỏ qua file này."
        )

    return chunks


def load_trusted_pdf_policies(
    policy_dir: Path | str,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Quét toàn bộ thư mục chính sách tin cậy để nạp các tài liệu PDF có text layer.

    Args:
        policy_dir: Thư mục chứa tài liệu chính sách.

    Returns:
        tuple (valid_chunks, skipped_files):
        - valid_chunks: Danh sách các chunk hợp lệ từ các PDF có text layer.
        - skipped_files: Danh sách các file bị bỏ qua kèm lý do (không làm dừng hệ thống).
    """
    root_dir = Path(policy_dir).resolve()
    if not root_dir.exists():
        logger.warning("Thư mục tài liệu chính sách không tồn tại: %s", policy_dir)
        return [], []

    valid_chunks: list[dict[str, Any]] = []
    skipped_files: list[dict[str, str]] = []

    for pdf_file in sorted(root_dir.rglob("*.pdf")):
        if pdf_file.name.startswith(("_", ".")):
            continue
        try:
            chunks = extract_pdf_chunks(pdf_file, base_dir=root_dir)
            valid_chunks.extend(chunks)
            logger.info("Đã trích xuất %d chunk từ PDF %s", len(chunks), pdf_file.name)
        except (PdfNoTextLayerError, PdfInvalidError) as exc:
            logger.warning("Bỏ qua file PDF không phù hợp: %s — Lý do: %s", pdf_file.name, exc)
            skipped_files.append({"file": str(pdf_file.name), "reason": str(exc)})
        except Exception as exc:
            logger.error("Lỗi không mong muốn khi đọc PDF %s: %s", pdf_file.name, exc)
            skipped_files.append({"file": str(pdf_file.name), "reason": str(exc)})

    return valid_chunks, skipped_files
