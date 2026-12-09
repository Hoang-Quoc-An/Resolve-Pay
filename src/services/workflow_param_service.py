"""Workflow Parameter Service (L3 Params).

Validates, manages, and evaluates operational workflow parameters including
tier limits, SLAs, duplicate windows, and velocity thresholds.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml
from fastapi import HTTPException

from src.agents.state import RiskScore
from src.models.approval import ApprovalTier
from src.models.workflow import (
    WorkflowParam,
    WorkflowParamsPayload,
    WorkflowParamStatus,
)
from src.services.logging_service import log_activity
from src.services.workflow_repository import (
    WorkflowRepository,
    workflow_repository,
)

logger = logging.getLogger(__name__)

DEFAULT_PARAMS_FILE = Path(__file__).parent.parent.parent / "data" / "workflow" / "params.yaml"

DEFAULT_PARAMS_PAYLOAD: dict[str, Any] = {
    "tier_limits": {
        "L1": {"max_amount": 200000, "requires_risk_score": ["low"]},
        "L2": {"max_amount": 500000},
        "L3": {"max_amount": 5000000, "note_required": True},
        "L4": {"max_amount": None, "dual_approval": True, "note_required": True},
    },
    "approval_sla_business_hours": {
        "L1": 2,
        "L2": 4,
        "L3": 8,
        "L4": 16,
    },
    "duplicate_window_seconds": 600,
    "velocity_threshold": 3,
    "velocity_lookback_days": 30,
    "partner_reconcile_sla_business_days": 30,
    "hold_expiry_minutes": 30,
}


def load_default_params_from_file() -> dict[str, Any]:
    """Load default L3 parameters from data/workflow/params.yaml."""
    if DEFAULT_PARAMS_FILE.exists():
        try:
            with open(DEFAULT_PARAMS_FILE, encoding="utf-8") as f:
                data = yaml.safe_load(f)
                if isinstance(data, dict) and "params" in data:
                    return data["params"]
        except Exception as exc:
            logger.warning("Không đọc được %s: %s", DEFAULT_PARAMS_FILE, exc)
    return DEFAULT_PARAMS_PAYLOAD


class WorkflowParamService:
    """Service managing L3 operational parameters with strict validator."""

    def __init__(self, repo: WorkflowRepository = workflow_repository) -> None:
        self.repo = repo

    def validate_payload(self, raw_payload: dict[str, Any]) -> WorkflowParamsPayload:
        """Validate parameter payload ensuring monotonicity, bounds, and no forbidden fields."""
        try:
            return WorkflowParamsPayload.model_validate(raw_payload)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=f"INVALID_PARAM_PAYLOAD: {exc}",
            ) from exc

    def get_active_params(self) -> WorkflowParamsPayload:
        """Retrieve currently ACTIVE parameter payload or fallback to file defaults."""
        record = self.repo.get_active_param()
        if record and record.payload:
            try:
                return WorkflowParamsPayload.model_validate(record.payload)
            except Exception:
                pass
        return WorkflowParamsPayload.model_validate(load_default_params_from_file())

    def get_active_param_record(self) -> WorkflowParam | None:
        """Retrieve active WorkflowParam ORM record."""
        return self.repo.get_active_param()

    def get_param_by_version_id(self, param_version_id: str) -> WorkflowParam | None:
        return self.repo.get_param_by_id(param_version_id)

    def create_param_version(
        self,
        raw_payload: dict[str, Any],
        created_by: str,
        param_version_id: str | None = None,
    ) -> WorkflowParam:
        """Validate and persist a new DRAFT parameter version."""
        validated = self.validate_payload(raw_payload)

        # Số hiệu kế tiếp lấy từ bản lớn nhất đang có, không phải từ bản ACTIVE:
        # bản nháp cũng chiếm số hiệu và cũng nằm dưới ràng buộc unique.
        next_ver = self.repo.get_max_param_version() + 1

        p_id = param_version_id or f"pv_{next_ver}_{uuid4().hex[:8]}"

        param_record = self.repo.create_param(
            param_version_id=p_id,
            version=next_ver,
            payload=validated.model_dump(),
            created_by=created_by,
            status=WorkflowParamStatus.DRAFT,
        )

        log_activity(
            action="param_version_created",
            actor=created_by,
            input_data={"version": next_ver, "params": validated.model_dump()},
            output_summary=f"Created workflow param version {p_id} (v{next_ver}) in DRAFT status",
        )

        return param_record

    def activate_param_version(
        self,
        param_version_id: str,
        actor_id: str = "SYSTEM",
    ) -> WorkflowParam:
        """Direct parameter activation is strictly forbidden.

        Parameters MUST be linked to a WorkflowVersion and activated atomically
        as part of the 2-signature workflow version approval lifecycle.
        """
        raise HTTPException(
            status_code=403,
            detail="DIRECT_ACTIVATION_FORBIDDEN: Workflow parameters cannot be activated independently. They must be linked to a WorkflowVersion and activated through the 2-signature approval lifecycle.",
        )

    def route_tier_dynamic(
        self,
        amount: float,
        risk_score: str,
        velocity_count: int = 0,
        fraud_flag: str | None = None,
        params: WorkflowParamsPayload | None = None,
    ) -> str:
        """Route approval tier using active parameters while preserving un-overridable code guardrails.

        Un-overridable code guardrails:
        1. risk_score == 'high' -> L4 immediately.
        2. Tier by amount (evaluated against dynamic tier_limits).
        3. velocity_count >= threshold -> promote 1 tier, cap at L4.
        4. fraud_flag in ('suspected', 'confirmed') -> minimum L3.
        5. tier == L1 and risk_score == 'medium' -> promote to L2.
        """
        active_params = params or self.get_active_params()
        risk_str = str(risk_score).lower()

        # Guardrail 1: High risk forces L4 immediately
        if risk_str == RiskScore.HIGH.value:
            return ApprovalTier.L4.value

        # Step 2: Route by amount based on dynamic tier limits
        l1_max = active_params.tier_limits["L1"].max_amount or 200000
        l2_max = active_params.tier_limits["L2"].max_amount or 500000
        l3_max = active_params.tier_limits["L3"].max_amount or 5000000

        if amount <= l1_max:
            tier_level = 1
        elif amount <= l2_max:
            tier_level = 2
        elif amount <= l3_max:
            tier_level = 3
        else:
            tier_level = 4

        # Guardrail 3: Velocity count promotes 1 tier up to L4
        vel_threshold = active_params.velocity_threshold
        if velocity_count >= vel_threshold:
            tier_level = min(tier_level + 1, 4)

        # Guardrail 4: Fraud suspected/confirmed requires at least L3
        if fraud_flag in ["suspected", "confirmed"]:
            tier_level = max(tier_level, 3)

        # Guardrail 5: Medium risk at L1 promotes to L2
        if tier_level == 1 and risk_str == RiskScore.MEDIUM.value:
            tier_level = 2

        tier_map = {1: "L1", 2: "L2", 3: "L3", 4: "L4"}
        return tier_map[tier_level]

    def route_tier_dynamic_with_version(
        self,
        amount: float,
        risk_score: str,
        velocity_count: int = 0,
        fraud_flag: str | None = None,
        params: WorkflowParamsPayload | None = None,
    ) -> tuple[str, str]:
        """Route approval tier and return tuple of (tier, param_version_id)."""
        active_record = self.get_active_param_record()
        param_version_id = active_record.param_version_id if active_record else "default"
        tier = self.route_tier_dynamic(
            amount=amount,
            risk_score=risk_score,
            velocity_count=velocity_count,
            fraud_flag=fraud_flag,
            params=params,
        )
        return tier, param_version_id


workflow_param_service = WorkflowParamService()
