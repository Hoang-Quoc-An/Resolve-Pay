"""SQLAlchemy models for the transaction and account tables."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, false
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


class TransactionStatus(StrEnum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"


class AccountType(StrEnum):
    PERSONAL = "personal"
    MERCHANT = "merchant"
    #: Tài khoản nghiệp vụ (`acc_suspense`, `acc_operator`). Hoàn tiền là bút
    #: toán ghi có cho khách nên phải có nơi ghi nợ đối ứng — không có thì hoàn
    #: tiền là tạo tiền từ hư không. Precheck "chỉ hoàn về tài khoản personal"
    #: giữ nguyên và vẫn đúng: tài khoản system không bao giờ là ĐÍCH hoàn tiền.
    SYSTEM = "system"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    LOCKED = "locked"


class Transaction(Base):
    __tablename__ = "transaction"

    tx_id: Mapped[str] = mapped_column(String, primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("customer.customer_id"),
        nullable=False,
    )
    counterparty_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("customer.customer_id"),
        nullable=True,
    )
    status: Mapped[TransactionStatus] = mapped_column(
        SQLAlchemyEnum(TransactionStatus, name="transaction_status"),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    merchant_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("account.account_id"),
        nullable=True,
    )
    reference_code: Mapped[str | None] = mapped_column(String, nullable=True)
    money_deducted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    partner_status: Mapped[str | None] = mapped_column(String, nullable=True)
    partner_reference: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: Giao dịch do panel bơm lỗi sinh ra. Dùng để **lọc lúc thống kê**, tuyệt
    #: đối không dùng để **rẽ nhánh lúc xử lý**: engine phải xử lý giao dịch mô
    #: phỏng y hệt giao dịch thật, nếu không thì demo không chứng minh được gì.
    is_simulated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        # `false()` để SQLAlchemy sinh literal đúng theo dialect. Viết thẳng
        # `text("0")` chạy trên SQLite nhưng Postgres từ chối: cột boolean
        # không nhận default kiểu integer.
        server_default=false(),
    )


class Account(Base):
    __tablename__ = "account"

    account_id: Mapped[str] = mapped_column(String, primary_key=True)
    customer_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("customer.customer_id"),
        nullable=True,
    )
    type: Mapped[AccountType] = mapped_column(
        SQLAlchemyEnum(
            AccountType,
            name="account_type",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
    )
    balance: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    status: Mapped[AccountStatus] = mapped_column(
        SQLAlchemyEnum(
            AccountStatus,
            name="account_status",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
    )
