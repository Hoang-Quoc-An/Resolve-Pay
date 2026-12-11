"""Idempotent customer transaction intents for the v2 money-movement API."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


class TransferIntentStatus(StrEnum):
    CREATED = "CREATED"
    POSTED = "POSTED"
    REJECTED = "REJECTED"


class TransferIntent(Base):
    __tablename__ = "transfer_intent"

    intent_id: Mapped[str] = mapped_column(String, primary_key=True)
    owner_id: Mapped[str] = mapped_column(String, ForeignKey("customer.customer_id"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    status: Mapped[TransferIntentStatus] = mapped_column(
        SQLAlchemyEnum(TransferIntentStatus, name="transfer_intent_status"), nullable=False
    )
    tx_id: Mapped[str | None] = mapped_column(String, ForeignKey("transaction.tx_id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PaymentPosting(Base):
    """Transaction posted for a single authenticated payment request."""

    __tablename__ = "payment_posting"

    tx_id: Mapped[str] = mapped_column(ForeignKey("transaction.tx_id"), primary_key=True)
    intent_id: Mapped[str] = mapped_column(ForeignKey("transfer_intent.intent_id"), index=True)
