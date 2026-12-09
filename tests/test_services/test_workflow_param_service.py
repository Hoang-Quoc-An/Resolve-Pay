"""Tests for WorkflowParamService and dynamic route tier (T-PA 111-115)."""

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.agents.state import RiskScore
from src.models.approval import ApprovalTier
from src.models.workflow import WorkflowParamsPayload
from src.services.db import Base
from src.services.workflow_param_service import WorkflowParamService
from src.services.workflow_repository import WorkflowRepository


@pytest.fixture
def param_service():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    repo = WorkflowRepository(session_factory=session_factory)
    svc = WorkflowParamService(repo=repo)
    yield svc
    engine.dispose()


def test_tpa_111_params_monotonicity_and_gaps(param_service: WorkflowParamService):
    """T-PA 111: Validator must reject non-monotonic tier limits, gaps, overlaps, or non-null L4."""
    # Valid payload
    valid = {
        "tier_limits": {
            "L1": {"max_amount": 200000},
            "L2": {"max_amount": 500000},
            "L3": {"max_amount": 5000000, "note_required": True},
            "L4": {"max_amount": None, "dual_approval": True, "note_required": True},
        },
        "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
        "duplicate_window_seconds": 600,
        "velocity_threshold": 3,
        "velocity_lookback_days": 30,
    }
    validated = param_service.validate_payload(valid)
    assert validated.tier_limits["L1"].max_amount == 200000

    # Non-monotonic (L2 <= L1)
    invalid_mono = dict(valid)
    invalid_mono["tier_limits"] = {
        "L1": {"max_amount": 500000},
        "L2": {"max_amount": 200000},
        "L3": {"max_amount": 5000000},
        "L4": {"max_amount": None},
    }
    with pytest.raises(HTTPException) as exc:
        param_service.validate_payload(invalid_mono)
    assert exc.value.status_code == 422

    # L4 is not null
    invalid_l4 = dict(valid)
    invalid_l4["tier_limits"] = {
        "L1": {"max_amount": 200000},
        "L2": {"max_amount": 500000},
        "L3": {"max_amount": 5000000},
        "L4": {"max_amount": 10000000},
    }
    with pytest.raises(HTTPException) as exc:
        param_service.validate_payload(invalid_l4)
    assert exc.value.status_code == 422


def test_tpa_112_params_bounds_and_forbidden_fields(param_service: WorkflowParamService):
    """T-PA 112: Validator must reject invalid SLA, negative window/velocity, and extra fields."""
    base = {
        "tier_limits": {
            "L1": {"max_amount": 200000},
            "L2": {"max_amount": 500000},
            "L3": {"max_amount": 5000000},
            "L4": {"max_amount": None},
        },
        "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
        "duplicate_window_seconds": 600,
        "velocity_threshold": 3,
        "velocity_lookback_days": 30,
    }

    # Negative duplicate window
    inv_window = dict(base, duplicate_window_seconds=-10)
    with pytest.raises(HTTPException):
        param_service.validate_payload(inv_window)

    # Negative SLA
    inv_sla = dict(base)
    inv_sla["approval_sla_business_hours"] = {"L1": -1, "L2": 4, "L3": 8, "L4": 16}
    with pytest.raises(HTTPException):
        param_service.validate_payload(inv_sla)

    # Extra unknown field (extra="forbid")
    inv_extra = dict(base, malicious_rule_override=True)
    with pytest.raises(HTTPException):
        param_service.validate_payload(inv_extra)


def test_tpa_113_route_tier_with_custom_dynamic_params(param_service: WorkflowParamService):
    """T-PA 113: route_tier_dynamic uses active tier limits when configured."""
    custom_params = WorkflowParamsPayload.model_validate(
        {
            "tier_limits": {
                "L1": {"max_amount": 300000},  # Raised to 300k
                "L2": {"max_amount": 1000000},  # Raised to 1M
                "L3": {"max_amount": 10000000},  # Raised to 10M
                "L4": {"max_amount": None},
            },
            "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
            "duplicate_window_seconds": 900,
            "velocity_threshold": 5,
            "velocity_lookback_days": 30,
        }
    )

    # Under new L1 (250k <= 300k) -> L1
    assert param_service.route_tier_dynamic(250000, "low", params=custom_params) == "L1"

    # Under new L2 (800k <= 1M) -> L2
    assert param_service.route_tier_dynamic(800000, "low", params=custom_params) == "L2"

    # Under new L3 (6M <= 10M) -> L3
    assert param_service.route_tier_dynamic(6000000, "low", params=custom_params) == "L3"

    # Over 10M -> L4
    assert param_service.route_tier_dynamic(12000000, "low", params=custom_params) == "L4"


def test_tpa_114_route_tier_preserves_unoverridable_guardrails(param_service: WorkflowParamService):
    """T-PA 114: Parameters CANNOT override high risk, fraud flag, velocity, or medium risk rules."""
    params = WorkflowParamsPayload.model_validate(
        {
            "tier_limits": {
                "L1": {"max_amount": 1000000},  # even if L1 is 1M
                "L2": {"max_amount": 2000000},
                "L3": {"max_amount": 5000000},
                "L4": {"max_amount": None},
            },
            "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
            "duplicate_window_seconds": 600,
            "velocity_threshold": 3,
            "velocity_lookback_days": 30,
        }
    )

    # 1. High risk forces L4 regardless of small amount (50k)
    assert param_service.route_tier_dynamic(50000, RiskScore.HIGH.value, params=params) == ApprovalTier.L4.value

    # 2. Fraud flag forces minimum L3 regardless of small amount (50k)
    assert (
        param_service.route_tier_dynamic(50000, "low", fraud_flag="suspected", params=params) == ApprovalTier.L3.value
    )

    # 3. Medium risk at L1 promotes to L2
    assert param_service.route_tier_dynamic(50000, RiskScore.MEDIUM.value, params=params) == ApprovalTier.L2.value

    # 4. Velocity count >= threshold promotes 1 tier up to L4
    assert param_service.route_tier_dynamic(50000, "low", velocity_count=3, params=params) == ApprovalTier.L2.value
    assert param_service.route_tier_dynamic(3000000, "low", velocity_count=3, params=params) == ApprovalTier.L4.value


def test_tpa_115_param_creation_and_activation(param_service: WorkflowParamService):
    """T-PA 115: Create parameter version, verify direct activation is blocked, and activate via workflow lifecycle."""
    payload = {
        "tier_limits": {
            "L1": {"max_amount": 250000},
            "L2": {"max_amount": 600000},
            "L3": {"max_amount": 6000000},
            "L4": {"max_amount": None},
        },
        "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
        "duplicate_window_seconds": 800,
        "velocity_threshold": 4,
        "velocity_lookback_days": 30,
        "partner_reconcile_sla_business_days": 30,
        "hold_expiry_minutes": 30,
    }

    created = param_service.create_param_version(payload, created_by="nv_admin")
    assert created.status.value == "DRAFT"

    # Direct activation without workflow approval lifecycle MUST be blocked (403)
    with pytest.raises(HTTPException) as exc:
        param_service.activate_param_version(created.param_version_id)
    assert exc.value.status_code == 403
    assert "DIRECT_ACTIVATION_FORBIDDEN" in str(exc.value.detail)

    # Activation through workflow version activation lifecycle succeeds
    yaml_content = "category: tru_tien_hai_lan\nversion: 2\nduplicate_window_seconds: 800"
    param_service.repo.create_version(
        version_id="wv_param_test_01",
        workflow_id="tru_tien_hai_lan",
        version=2,
        authored_by="nv_admin",
        source_yaml=yaml_content,
        content_hash="mock_hash",
        param_version_id=created.param_version_id,
    )
    param_service.repo.activate_version("wv_param_test_01", actor_id="nv_l4_approver")

    active_param = param_service.get_active_param_record()
    assert active_param is not None
    assert active_param.param_version_id == created.param_version_id
    assert active_param.status.value == "ACTIVE"

    active_payload = param_service.get_active_params()
    assert active_payload.tier_limits["L1"].max_amount == 250000
    assert active_payload.duplicate_window_seconds == 800
    assert active_payload.partner_reconcile_sla_business_days == 30
    assert active_payload.hold_expiry_minutes == 30
