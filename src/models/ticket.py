"""Persistent ticket owned by Role 1 and enriched by later workflow roles."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


class Ticket(Base):
    __tablename__ = "ticket"
    __table_args__ = (Index("ix_ticket_customer_id", "customer_id"),)

    ticket_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customer.customer_id"), nullable=False)
    tx_id: Mapped[str | None] = mapped_column(ForeignKey("transaction.tx_id"), nullable=True)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(100), nullable=False)
    form_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    classification: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str] = mapped_column(String(50), nullable=False)
    clause_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    evidence: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)
    sla_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    appeal_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Bản workflow gán MỘT LẦN lúc tạo ticket, không tra lại (ADR-004). Không
    #: suy ra được từ `created_at` vì một version có thể bị rollback rồi kích
    #: hoạt lại. `null` = ticket tạo trước khi có cột, engine dùng bản ACTIVE.
    workflow_version_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
