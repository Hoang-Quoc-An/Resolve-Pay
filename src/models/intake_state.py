"""Trạng thái có cấu trúc của Agent tiếp nhận khiếu nại (R2).

Đặc tả: `docs/phan-cong-nang-cap-tro-ly-ai-rag.md` §R2 · ADR-007 · ADR-008.

Vì sao có bảng riêng thay vì nhét thêm cột vào `conversation`:

1. **`conversation` là hạ tầng chung của R1** cho cả hai loại hội thoại. Trạng
   thái intake chỉ có nghĩa với `complaint_intake`; đặt nó cạnh `phase` nghĩa là
   mọi thread hỏi đáp chính sách cũng mang theo bốn cột luôn `NULL`.
2. **Vòng đời khác nhau.** `phase` mô tả *khách còn gõ được không*; `state` dưới
   đây mô tả *agent đang thiếu gì*. Gộp hai trục vào một cột là cách chắc chắn
   nhất để một lần sửa luật khóa thread làm hỏng luật thu thập slot.
3. **`message` là append-only, còn state này thì không.** Slot được đính chính
   qua từng lượt. Trộn dữ liệu sửa được vào bảng bằng chứng là mất bằng chứng.

Bảng giữ đúng một dòng cho mỗi conversation. Không có bộ nhớ xuyên conversation:
mọi truy vấn ở đây đều đi qua `conversation_id` của chính lượt đang xử lý.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class IntakeState(StrEnum):
    """State machine tiếp nhận — `phan-cong-nang-cap-tro-ly-ai-rag.md` §R2.

    `COLLECTING → SELECTING_TRANSACTION → CONFIRMING → SUBMITTING → CREATED`.

    `SUBMITTING` là pha *đang gọi đường tạo ticket*. Nó tồn tại để một lần gửi
    hỏng giữa chừng còn phân biệt được với "khách chưa bấm xác nhận" — không có
    nó thì mọi lần retry đều trông giống lượt xác nhận đầu tiên.
    """

    COLLECTING = "COLLECTING"
    SELECTING_TRANSACTION = "SELECTING_TRANSACTION"
    CONFIRMING = "CONFIRMING"
    SUBMITTING = "SUBMITTING"
    CREATED = "CREATED"


class IntakeSession(Base):
    """Bộ nhớ có cấu trúc của một thread tiếp nhận. Một thread đúng một dòng."""

    __tablename__ = "intake_session"
    __table_args__ = (Index("ix_intake_session_customer_id", "customer_id"),)

    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversation.conversation_id"), primary_key=True
    )
    #: Lặp lại `conversation.customer_id` có chủ đích. Owner guard của R2 không
    #: được phép phụ thuộc vào việc bảng khác còn nguyên vẹn: một dòng intake
    #: trỏ nhầm thread phải hỏng lúc kiểm quyền, không phải lúc tạo ticket.
    customer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default=IntakeState.COLLECTING.value)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    #: Slot đã bóc tách được: `date`, `amount`, `merchant`, `tx_code`, `recipient`,
    #: `merchant_type`, `service_delivered`. Chỉ chứa dữ liệu khách tự khai.
    slots: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    #: Ảnh chụp danh sách ứng viên đã **hiển thị cho khách**, không phải kết quả
    #: truy vấn mới nhất. Khách chọn trên danh sách nào thì phải xác thực trên
    #: đúng danh sách đó, nếu không một lượt chọn có thể trỏ sang giao dịch mà
    #: khách chưa từng nhìn thấy.
    candidates: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    selected_tx_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Sinh khi vào `CONFIRMING`, gửi kèm bản xác nhận cuối và phải quay lại
    #: nguyên vẹn ở lượt xác nhận. Đây là idempotency key của việc tạo ticket:
    #: refresh, double-click hay retry đều mang cùng một token.
    confirmation_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ticket_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
