"""Persistence and validation models for configurable workflow v2.

R3 owns the approval-request, signature, and parameter tables.  The workflow
definition/version tables are intentionally kept to the shared persistence
contract needed by R2/R3; compiler and runtime behaviour remains owned by R2.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import Mapped, mapped_column

from src.services.db import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class WorkflowVersionStatus(StrEnum):
    DRAFT = "DRAFT"
    INVALID = "INVALID"
    VALIDATED = "VALIDATED"
    DRY_RUN_DONE = "DRY_RUN_DONE"
    AWAITING_SIGNATURES = "AWAITING_SIGNATURES"
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    ARCHIVED = "ARCHIVED"


class WorkflowChangeRequestStatus(StrEnum):
    AWAITING_SIGNATURES = "AWAITING_SIGNATURES"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ACTIVATED = "ACTIVATED"
    ROLLED_BACK = "ROLLED_BACK"


class WorkflowParamStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    ARCHIVED = "ARCHIVED"


class WorkflowParam(Base):
    __tablename__ = "workflow_param"
    __table_args__ = (
        UniqueConstraint("version", name="uq_workflow_param_version"),
        Index("ix_workflow_param_status", "status"),
    )

    param_version_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[WorkflowParamStatus] = mapped_column(
        SQLAlchemyEnum(
            WorkflowParamStatus,
            name="workflow_param_status",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
        default=WorkflowParamStatus.DRAFT,
    )
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkflowDefinition(Base):
    """Shared workflow identity owned functionally by R2."""

    __tablename__ = "workflow_definition"

    workflow_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkflowVersion(Base):
    """Shared version contract required by the R3 approval workflow."""

    __tablename__ = "workflow_version"
    __table_args__ = (
        UniqueConstraint("workflow_id", "version", name="uq_workflow_version_workflow_id_version"),
        Index("ix_workflow_version_workflow_status", "workflow_id", "status"),
        # PostgreSQL honours this as a partial unique index.  SQLite also
        # supports it, while other backends retain the regular composite index.
        Index(
            "uq_workflow_version_one_active",
            "workflow_id",
            unique=True,
            sqlite_where=text("status = 'ACTIVE'"),
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    version_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_definition.workflow_id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[WorkflowVersionStatus] = mapped_column(
        SQLAlchemyEnum(
            WorkflowVersionStatus,
            name="workflow_version_status",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
        default=WorkflowVersionStatus.DRAFT,
    )
    compiled_artifact: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_yaml: Mapped[str | None] = mapped_column(Text, nullable=True)
    authored_by: Mapped[str] = mapped_column(String(128), nullable=False)
    based_on_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    param_version_id: Mapped[str | None] = mapped_column(ForeignKey("workflow_param.param_version_id"), nullable=True)
    dry_run_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    dry_run_blocking_flags: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    dry_run_orange_flags: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkflowChangeRequest(Base):
    __tablename__ = "workflow_change_request"
    __table_args__ = (
        Index("ix_workflow_change_request_version", "version_id"),
        Index("ix_workflow_change_request_status", "status"),
        Index(
            "uq_workflow_change_request_active_version",
            "version_id",
            unique=True,
            sqlite_where=text("status = 'AWAITING_SIGNATURES'"),
            postgresql_where=text("status = 'AWAITING_SIGNATURES'"),
        ),
    )

    request_id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"CR-{uuid4().hex[:12].upper()}"
    )
    version_id: Mapped[str] = mapped_column(ForeignKey("workflow_version.version_id"), nullable=False)
    submitted_by: Mapped[str] = mapped_column(String(128), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    natural_language_input: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[WorkflowChangeRequestStatus] = mapped_column(
        SQLAlchemyEnum(
            WorkflowChangeRequestStatus,
            name="workflow_change_request_status",
            values_callable=lambda enum_class: [member.value for member in enum_class],
        ),
        nullable=False,
        default=WorkflowChangeRequestStatus.AWAITING_SIGNATURES,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowSignature(Base):
    __tablename__ = "workflow_signature"
    __table_args__ = (
        UniqueConstraint("request_id", "approver_id", name="uq_workflow_signature_request_approver"),
        Index("ix_workflow_signature_request", "request_id"),
        Index("ix_workflow_signature_approver", "approver_id"),
    )

    signature_id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"SIG-{uuid4().hex[:12].upper()}"
    )
    request_id: Mapped[str] = mapped_column(ForeignKey("workflow_change_request.request_id"), nullable=False)
    approver_id: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class TierLimit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_amount: int | None = Field(default=None, ge=0)
    requires_risk_score: list[str] = Field(default_factory=list)
    note_required: bool = False
    dual_approval: bool = False


class WorkflowParamsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier_limits: dict[str, TierLimit]
    approval_sla_business_hours: dict[str, int]
    duplicate_window_seconds: int = Field(gt=0)
    velocity_threshold: int = Field(ge=1)
    velocity_lookback_days: int = Field(ge=1)
    partner_reconcile_sla_business_days: int = Field(default=30, ge=1)
    hold_expiry_minutes: int = Field(default=30, ge=1)

    @model_validator(mode="after")
    def validate_tiers(self) -> WorkflowParamsPayload:
        expected = ("L1", "L2", "L3", "L4")
        if tuple(self.tier_limits) != expected or tuple(self.approval_sla_business_hours) != expected:
            raise ValueError("tier_limits and approval_sla_business_hours must contain L1, L2, L3, L4 in order")

        limits = [self.tier_limits[tier].max_amount for tier in expected]
        if limits[-1] is not None:
            raise ValueError("L4.max_amount must be null")
        finite_limits = [limit for limit in limits[:-1] if limit is not None]
        if len(finite_limits) != 3 or any(left >= right for left, right in zip(finite_limits, finite_limits[1:])):
            raise ValueError("tier limits must increase monotonically without overlap or gaps")

        if any(hours <= 0 for hours in self.approval_sla_business_hours.values()):
            raise ValueError("approval SLA must be positive")
        return self
