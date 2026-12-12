"""Model Pydantic & Exceptions cho Chính sách (Policy) & Vết truy vết (Activity Log) - Role 4."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SourceType(StrEnum):
    """Mức độ ràng buộc của nguồn chính sách."""

    PHAP_LY = "phap_ly"
    SOP_NOI_BO = "sop_noi_bo"
    CHINH_SACH_MERCHANT = "chinh_sach_merchant"


class PolicyOutcome(StrEnum):
    """Kết luận nghiệp vụ của điều khoản chính sách."""

    DUOC_HOAN = "duoc_hoan"
    KHONG_DUOC_HOAN = "khong_duoc_hoan"
    ROUTE_MERCHANT = "route_merchant"
    CHO_DOI_SOAT = "cho_doi_soat"
    CHUYEN_NHAN_VIEN = "chuyen_nhan_vien"
    HO_TRO_HOAN_TRA = "ho_tro_hoan_tra"
    KHONG_HANH_DONG = "khong_hanh_dong"


class Policy(BaseModel):
    """Bảng policy — Cấu trúc điều khoản chính sách."""

    policy_id: str = Field(..., examples=["POL-0011"], description="Mã chính sách duy nhất")
    clause_code: str = Field(
        ..., examples=["SOP-DUP-INTERNAL"], description="Mã tham chiếu bất biến dùng trong Workflow"
    )
    source_type: SourceType = Field(..., description="Nguồn chính sách")
    source_ref: str = Field(..., description="Trích dẫn nguồn văn bản")
    applies_to: dict[str, Any] = Field(default_factory=dict, description="Điều kiện áp dụng")
    effective_from: str = Field(..., examples=["2026-01-01"], description="Ngày bắt đầu hiệu lực (YYYY-MM-DD)")
    effective_to: str | None = Field(default=None, examples=[None], description="Ngày kết thúc hiệu lực, null = vô hạn")
    outcome: PolicyOutcome = Field(..., description="Kết luận nghiệp vụ")
    citation_customer: str = Field(..., description="Trích dẫn giải thích cho khách hàng")
    citation_internal: str = Field(..., description="Trích dẫn diễn giải nội bộ cho người duyệt")
    #: Ba trường nối điều khoản tới đoạn văn bản gốc trong `data/policy_docs/`.
    #: `excerpt` KHÔNG lưu ở đây — đọc từ tệp nguồn lúc truy vấn, dùng `anchor_text`
    #: làm mốc. Lưu bản sao là tạo hai bản của cùng một sự thật.
    source_doc: str | None = Field(
        default=None,
        examples=["sop_noi_bo/sop-trung-lap.md"],
        description="Đường dẫn tương đối trong data/policy_docs/",
    )
    page: int | None = Field(default=None, description="Số trang (PDF); null với văn bản Markdown")
    anchor_text: str | None = Field(
        default=None,
        examples=["## Điều 3. Trùng lặp phát sinh phía ví"],
        description="Chuỗi định vị điều khoản trong tệp nguồn",
    )


class ActivityLog(BaseModel):
    """Bảng activity_log — Nhật ký vết truy vết (Audit Trail). Append-only."""

    log_id: str = Field(..., examples=["LOG-000001"], description="Mã bản ghi log duy nhất")
    ticket_id: str = Field(..., examples=["TCK-000456"], description="Mã ticket liên quan")
    actor: str = Field(..., examples=["AI_AGENT"], description="Tác nhân thực hiện (CUSTOMER, AI_AGENT, nv_101...)")
    action: str = Field(..., examples=["LOOKUP_POLICY"], description="Hành động thực hiện")
    input_hash: str = Field(..., description="SHA-256 hash của payload (không lưu dữ liệu thô nhạy cảm)")
    output_summary: str = Field(..., description="Tóm tắt kết quả xử lý")
    approval_id: str | None = Field(default=None, description="Mã duyệt liên quan (nếu có)")
    timestamp: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(), description="Thời điểm ghi log (ISO8601)"
    )
    context: dict[str, Any] = Field(
        default_factory=dict,
        exclude=True,
        description="Metadata định danh tương thích, không xuất ra audit API",
    )

    def get(self, key: str, default: Any = None) -> Any:
        """Compatibility accessor for callers that previously received dictionaries."""
        if hasattr(self, key):
            return getattr(self, key)
        return self.context.get(key, default)


class PolicyNotEffectiveError(Exception):
    """Lỗi 409: Không có điều khoản nào có hiệu lực tại thời điểm giao dịch."""

    def __init__(self, clause_code: str, tx_date: str):
        self.clause_code = clause_code
        self.tx_date = tx_date
        super().__init__(f"Không có chính sách {clause_code} nào có hiệu lực tại mốc thời gian {tx_date}")


class PolicyOverlapError(Exception):
    """Lỗi 409: Chồng lấn khoảng hiệu lực giữa các phiên bản chính sách (Lỗi cấu hình)."""

    def __init__(self, clause_code: str, count: int):
        self.clause_code = clause_code
        self.count = count
        super().__init__(f"Lỗi cấu hình: Tìm thấy {count} bản ghi chính sách {clause_code} chồng lấn hiệu lực")


class PolicyCitationConfigurationError(ValueError):
    """Registry trỏ sai tài liệu gốc; không được thay bằng citation viết sẵn."""
