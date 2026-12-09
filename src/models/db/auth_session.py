from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .customer import Customer


class AuthSession(Base):
    __tablename__ = "auth_session"

    session_token: Mapped[str] = mapped_column(
        String(500),
        primary_key=True,
    )

    customer_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("customer.customer_id"),
        nullable=False,
    )

    issued_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
    )

    otp_attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    customer: Mapped["Customer"] = relationship(
        back_populates="auth_sessions",
    )
