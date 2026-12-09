from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .auth_session import AuthSession


class Customer(Base):
    __tablename__ = "customer"

    customer_id: Mapped[str] = mapped_column(
        String(50),
        primary_key=True,
    )

    phone_number: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False,
    )

    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    kyc_status: Mapped[str] = mapped_column(
        Enum("verified", "unverified", name="kyc_status_enum"),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
    )

    auth_sessions: Mapped[list["AuthSession"]] = relationship(
        back_populates="customer",
        cascade="all, delete-orphan",
    )
