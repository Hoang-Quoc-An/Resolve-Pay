"""Workflow Parameter Service (L3 Params).

Validates, manages, and evaluates operational workflow parameters including
tier limits, SLAs, duplicate windows, and velocity thresholds.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml
from fastapi import HTTPException

from src.agents.state import RiskScore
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


@dataclass
class TierDecision:
    tier: str
    reasons: list[str]


def money(amount: float) -> str:
    value = f"{Decimal(str(amount)):,f}"
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value.translate(str.maketrans({",": ".", ".": ","})) + " đồng"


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
        return self.active_routing_params()[0]

    def active_routing_params(self) -> tuple[WorkflowParamsPayload, str]:
        record = self.get_active_param_record()
        if record and record.payload:
            try:
                return WorkflowParamsPayload.model_validate(record.payload), record.param_version_id
            except ValueError:
                pass
        return WorkflowParamsPayload.model_validate(load_default_params_from_file()), "default"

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
        return self.explain_tier(amount, risk_score, velocity_count, fraud_flag, params).tier

    def explain_tier(
        self,
        amount: float,
        risk_score: str,
        velocity_count: int = 0,
        fraud_flag: str | None = None,
        params: WorkflowParamsPayload | None = None,
    ) -> TierDecision:
        params = params or self.get_active_params()
        risk = str(risk_score).lower()
        if risk == RiskScore.HIGH.value:
            return TierDecision("L4", [f"Đề xuất {money(amount)} có mức rủi ro cao, bắt buộc duyệt ở L4."])

        limits = [
            params.tier_limits[f"L{i}"].max_amount or fallback
            for i, fallback in enumerate((200000, 500000, 5000000), start=1)
        ]
        level = next((i for i, limit in enumerate(limits, start=1) if amount <= limit), 4)
        if level == 1:
            basis = f"trong hạn mức L1 ({money(limits[0])})"
        else:
            basis = f"vượt hạn mức L{level - 1} ({money(limits[level - 2])})"
        reasons = [f"Số tiền {money(amount)} {basis}, thuộc cấp L{level}."]
        if velocity_count >= params.velocity_threshold and level < 4:
            level += 1
            reasons.append(
                f"Đã có {velocity_count} đề xuất hoàn tiền trong 30 ngày, "
                f"đạt ngưỡng {params.velocity_threshold}, nâng lên L{level}."
            )
        if fraud_flag in ("suspected", "confirmed") and level < 3:
            flag = "nghi ngờ gian lận" if fraud_flag == "suspected" else "gian lận đã xác nhận"
            reasons.append(f"Cờ {flag} yêu cầu cấp duyệt tối thiểu L3.")
            level = 3
        if level == 1 and risk == RiskScore.MEDIUM.value:
            reasons.append("Mức rủi ro trung bình nâng cấp duyệt từ L1 lên L2.")
            level = 2
        return TierDecision(f"L{level}", reasons)

    def route_tier_dynamic_with_version(
        self,
        amount: float,
        risk_score: str,
        velocity_count: int = 0,
        fraud_flag: str | None = None,
        params: WorkflowParamsPayload | None = None,
    ) -> tuple[str, str]:
        """Route approval tier and return tuple of (tier, param_version_id)."""
        active, param_version_id = self.active_routing_params()
        tier = self.route_tier_dynamic(
            amount=amount,
            risk_score=risk_score,
            velocity_count=velocity_count,
            fraud_flag=fraud_flag,
            params=params or active,
        )
        return tier, param_version_id


workflow_param_service = WorkflowParamService()
