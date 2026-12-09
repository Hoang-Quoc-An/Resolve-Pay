"""Bảng `activity_log` — nhật ký vết truy vết, append-only.

Đặc tả: `docs/03-ky-thuat/02-api-du-lieu-va-bao-mat.md` §activity_log và
`docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §7.

Đây không phải việc mới của v2 mà là **lỗ hổng của v1**: kiến trúc tổng quan
§5 ghi `activity_log` append-only là cách hiện thực hóa TT23-15A "lưu nhật ký
giao dịch phục vụ tra soát", và guardrail G5 dựa vào nó — trong khi nhật ký
thật thì nằm trong một list cấp module và bay sạch mỗi lần khởi động lại.

Không `UPDATE`, không `DELETE`, không endpoint nào sửa được. Model này cố ý
chỉ có đường ghi thêm.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


class ActivityLogRecord(Base):
    __tablename__ = "activity_log"
    __table_args__ = (
        Index("ix_activity_log_ticket_id", "ticket_id"),
        Index("ix_activity_log_timestamp", "timestamp"),
    )

    log_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticket_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    #: SHA-256 của payload. **Không lưu dữ liệu nhạy cảm dạng thô** — ràng buộc
    #: PDPA, không phải quy ước.
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    output_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    approval_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: Bản workflow đang chạy lúc ghi. Cho phép cắt nhật ký theo version khi đo
    #: xem một lần đổi rule đã tốt lên hay chưa.
    workflow_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
