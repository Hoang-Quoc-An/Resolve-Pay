"""Unit tests cho PDF Policy Loader (Role 4 - RAG).

Kiểm tra:
1. Trích xuất text layer từ file PDF hợp lệ có phân trang và heading.
2. Tính toán content hash và metadata (source_doc, page, chunk_id, citation_customer).
3. Bỏ qua an toàn các file PDF scan/rỗng không có text layer (PdfNoTextLayerError).
4. Xử lý lỗi file hỏng (PdfInvalidError).
5. Quét thư mục policies và ghi log file bỏ qua mà không làm crash hệ thống.
"""

import io
from pathlib import Path

import pypdf
import pytest

from src.services.pdf_policy_loader import (
    PdfInvalidError,
    PdfNoTextLayerError,
    compute_content_hash,
    extract_pdf_chunks,
    load_trusted_pdf_policies,
)


def _create_sample_pdf_with_text(pages_text: list[str]) -> bytes:
    """Tạo file PDF mẫu có text layer chuẩn trong bộ nhớ để test."""
    writer = pypdf.PdfWriter()

    # Font Type1 chuẩn Helvetica
    font_dict = pypdf.generic.DictionaryObject(
        {
            pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Font"),
            pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Type1"),
            pypdf.generic.NameObject("/BaseFont"): pypdf.generic.NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font_dict)

    res_dict = pypdf.generic.DictionaryObject(
        {pypdf.generic.NameObject("/Font"): pypdf.generic.DictionaryObject({pypdf.generic.NameObject("/F1"): font_ref})}
    )

    for text in pages_text:
        page = writer.add_blank_page(width=612, height=792)
        page[pypdf.generic.NameObject("/Resources")] = res_dict

        lines = text.split("\n")
        stream_parts = ["BT", "/F1 12 Tf", "50 720 Td"]
        for idx, line in enumerate(lines):
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if idx == 0:
                stream_parts.append(f"({escaped}) Tj")
            else:
                stream_parts.append(f"0 -20 Td ({escaped}) Tj")
        stream_parts.append("ET")

        stream_content = "\n".join(stream_parts).encode("latin-1", errors="replace")
        stream_obj = pypdf.generic.DecodedStreamObject()
        stream_obj.set_data(stream_content)
        page[pypdf.generic.NameObject("/Contents")] = writer._add_object(stream_obj)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _create_blank_pdf(num_pages: int = 1) -> bytes:
    """Tạo file PDF trắng không có text layer (mô phỏng file scan / rỗng)."""
    writer = pypdf.PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=612, height=792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class TestPdfPolicyLoader:
    def test_compute_content_hash(self):
        hash1 = compute_content_hash("Nội dung chính sách bồi hoàn")
        hash2 = compute_content_hash("Nội dung chính sách bồi hoàn")
        hash3 = compute_content_hash("Nội dung khác")
        assert hash1 == hash2
        assert hash1 != hash3
        assert len(hash1) == 64

    def test_extract_pdf_chunks_valid_text_layer(self, tmp_path: Path):
        pdf_file = tmp_path / "quy_dinh_tra_soat.pdf"
        page1_content = "## Dieu 1. Pham vi tiep nhan\nVi dien tu tiep nhan khieu nai trong 60 ngay."
        page2_content = (
            "## Dieu 2. Thoi han xu ly\nMa tra cuu: TT-SLA-30\nThoi han xu ly khieu nai toi da 30 ngay lam viec."
        )

        pdf_bytes = _create_sample_pdf_with_text([page1_content, page2_content])
        pdf_file.write_bytes(pdf_bytes)

        chunks = extract_pdf_chunks(pdf_file, base_dir=tmp_path)
        assert len(chunks) >= 2

        # Kiểm tra metadata chunk 1
        c1 = chunks[0]
        assert c1["source_type"] == "pdf"
        assert c1["source_doc"] == "quy_dinh_tra_soat.pdf"
        assert c1["page"] == 1
        assert "Dieu 1" in c1["heading"]
        assert "60 ngay" in c1["body"]
        assert c1["content_hash"] is not None

        # Kiểm tra metadata chunk 2
        c2 = chunks[1]
        assert c2["page"] == 2
        assert "Dieu 2" in c2["heading"]
        assert c2["clause_code"] == "TT-SLA-30"
        assert "30 ngay" in c2["body"]

    def test_extract_pdf_no_text_layer_raises_error(self, tmp_path: Path):
        blank_pdf = tmp_path / "scanned_doc.pdf"
        blank_pdf.write_bytes(_create_blank_pdf(num_pages=2))

        with pytest.raises(PdfNoTextLayerError) as exc_info:
            extract_pdf_chunks(blank_pdf, base_dir=tmp_path)
        assert "không có text layer" in str(exc_info.value)

    def test_extract_pdf_corrupted_file_raises_invalid_error(self, tmp_path: Path):
        corrupt_pdf = tmp_path / "corrupt.pdf"
        corrupt_pdf.write_text("not a real pdf content", encoding="utf-8")

        with pytest.raises(PdfInvalidError):
            extract_pdf_chunks(corrupt_pdf, base_dir=tmp_path)

    def test_extract_pdf_nonexistent_file_raises_invalid_error(self, tmp_path: Path):
        non_existent = tmp_path / "missing.pdf"
        with pytest.raises(PdfInvalidError):
            extract_pdf_chunks(non_existent, base_dir=tmp_path)

    def test_load_trusted_pdf_policies_scans_directory_and_skips_invalid(self, tmp_path: Path):
        # 1 valid PDF
        valid_pdf = tmp_path / "policy_valid.pdf"
        valid_pdf.write_bytes(_create_sample_pdf_with_text(["## Quy dinh ResolvePay\nNoi dung hop le"]))

        # 1 scanned PDF (no text layer)
        scanned_pdf = tmp_path / "policy_scan.pdf"
        scanned_pdf.write_bytes(_create_blank_pdf(1))

        # 1 corrupt PDF
        corrupt_pdf = tmp_path / "policy_corrupt.pdf"
        corrupt_pdf.write_bytes(b"garbage-bytes")

        valid_chunks, skipped = load_trusted_pdf_policies(tmp_path)

        assert len(valid_chunks) >= 1
        assert any(c["source_doc"] == "policy_valid.pdf" for c in valid_chunks)

        assert len(skipped) == 2
        skipped_names = [s["file"] for s in skipped]
        assert "policy_scan.pdf" in skipped_names
        assert "policy_corrupt.pdf" in skipped_names
