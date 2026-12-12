"""One voluntary return per original transfer. Ticket.state owns the lifecycle."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


class ReturnRequest(Base):
    __tablename__ = "return_request"

    tx_id: Mapped[str] = mapped_column(ForeignKey("transaction.tx_id"), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(ForeignKey("ticket.ticket_id"), unique=True)
    recipient_id: Mapped[str | None] = mapped_column(ForeignKey("customer.customer_id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    journal_id: Mapped[str | None] = mapped_column(String, unique=True)
    partner_reference: Mapped[str | None] = mapped_column(String)
    reason: Mapped[str | None] = mapped_column(String)
