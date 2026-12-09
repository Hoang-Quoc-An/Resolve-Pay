from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, Field, field_validator

from src.agents.state import ComplaintCategory, TicketState

REASON_CODES_BY_CATEGORY: dict[ComplaintCategory, set[str]] = {
    ComplaintCategory.CHUYEN_NHAM: {
        "wrong_recipient_number",
        "wrong_person",
        "suspected_scam",
        "other",
    },
    ComplaintCategory.TIEN_CHUA_VE: {
        "recipient_not_received",
        "failed_but_deducted",
        "processing_too_long",
        "other",
    },
    ComplaintCategory.TRU_TIEN_HAI_LAN: {
        "trung_2_lan_cung_don",
        "charged_but_order_missing",
        "other",
    },
    ComplaintCategory.HOAN_TIEN: {
        "service_not_provided",
        "cancelled_before_service",
        "third_party_failure",
        "other",
    },
    ComplaintCategory.OTHER_PROBLEM: {"manual_review"},
}


class ComplaintCreateRequest(BaseModel):
    """Request đã chốt cho POST /complaints."""

    allowed_attachment_extensions: ClassVar[set[str]] = {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".pdf",
    }

    category: ComplaintCategory
    reason_code: str = Field(..., min_length=1)
    tx_id: str = Field(..., min_length=1, examples=["GD-3003"])
    note: str = Field(default="", max_length=500)
    attachment: list[str] = Field(default_factory=list, max_length=3)
    merchant_type: str | None = Field(default=None, max_length=100)
    service_delivered: bool | None = None

    @field_validator("tx_id")
    @classmethod
    def tx_id_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("tx_id is required")
        return cleaned

    @field_validator("attachment")
    @classmethod
    def attachment_must_be_image_or_pdf(cls, value: list[str]) -> list[str]:
        for item in value:
            lower_name = item.lower()
            if not any(lower_name.endswith(ext) for ext in cls.allowed_attachment_extensions):
                raise ValueError("attachment must reference an image or PDF file")
        return value


class ComplaintCreateResponse(BaseModel):
    """Response đã chốt cho POST /complaints."""

    ticket_id: str = Field(..., examples=["TCK-000456"])
    state: TicketState = Field(default=TicketState.NEW)


class ManualReviewAction(StrEnum):
    """Các lối ra mà nhân viên có thể chọn cho một ca xem xét thủ công.

    Mỗi giá trị tương ứng đúng một chuyển trạng thái hợp lệ trong state machine;
    không có lối tắt nào bỏ qua ma trận chuyển trạng thái.
    """

    RECLASSIFY = "reclassify"
    NO_ACTION = "no_action"
    ESCALATE_FRAUD = "escalate_fraud"
    RETRY_EXECUTION = "retry_execution"
    CLOSE = "close"


class ManualReviewRequest(BaseModel):
    """Payload cho POST /staff/complaints/{ticket_id}/review."""

    action: ManualReviewAction = Field(..., description="Lối ra được chọn cho ca này")
    note: str = Field(..., min_length=3, max_length=1000, description="Căn cứ cho quyết định, ghi vào audit")
    category: ComplaintCategory | None = Field(
        default=None, description="Loại khiếu nại phân lại (bắt buộc khi action=reclassify)"
    )
    reason_code: str | None = Field(default=None, description="Lý do phân lại (bắt buộc khi action=reclassify)")
    clause_code: str | None = Field(default=None, description="Mã điều khoản làm căn cứ (dùng khi action=no_action)")


class ManualReviewResponse(BaseModel):
    """Response cho POST /staff/complaints/{ticket_id}/review."""

    ticket_id: str
    state: TicketState
    message: str
