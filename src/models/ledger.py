"""Sổ cái bút toán kép — bảng `ledger_entry` append-only.

Đặc tả: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §1. Quyết định nền:
[ADR-005](docs/01-nen-tang/02-kien-truc-va-quyet-dinh.md).

Không `UPDATE`, không `DELETE`. Sửa sai bằng bút toán đảo, không bằng xóa
dòng — cùng ràng buộc với `activity_log` và `approval_chain`. Vì vậy model này
cố tình không có đường ghi đè: `ledger_service` chỉ `INSERT`.

`transaction` là bản ghi **ý định giao dịch**, `status` của nó đổi được. Sổ thì
bất biến. Hai khái niệm khác nhau, không trộn vào một bảng — xem ADR-005.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


class LedgerDirection(StrEnum):
    """Hướng của một bút toán. `amount` luôn dương, hướng nằm ở đây."""

    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class LedgerEntry(Base):
    __tablename__ = "ledger_entry"
    __table_args__ = (
        Index("ix_ledger_entry_journal_id", "journal_id"),
        Index("ix_ledger_entry_account_id", "account_id"),
        Index("ix_ledger_entry_tx_id", "tx_id"),
        Index("ix_ledger_entry_proposal_id", "proposal_id"),
    )

    entry_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    #: Nhóm các bút toán đối ứng của cùng một chuyển động. Bất biến I1 kiểm
    #: trong phạm vi khóa này: SUM(DEBIT) == SUM(CREDIT).
    journal_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tx_id: Mapped[str | None] = mapped_column(ForeignKey("transaction.tx_id"), nullable=True)
    #: Không đặt FK: `refund_proposal` chưa phải bảng SQLAlchemy (R3 sở hữu vòng
    #: đời của nó). Ràng buộc lỏng ở đây tốt hơn là ép sổ phụ thuộc vào chỗ lưu
    #: của một bảng đang đổi.
    proposal_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("account.account_id"), nullable=False)
    direction: Mapped[LedgerDirection] = mapped_column(
        SQLAlchemyEnum(
            LedgerDirection,
            name="ledger_direction",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    #: Số dư tài khoản sau bút toán này. Dùng dò lệch mà không phải cộng lại
    #: toàn bộ lịch sử.
    balance_after: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
