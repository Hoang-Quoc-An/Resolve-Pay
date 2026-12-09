"""Tests for workflow models, database constraints, indexes, and integrity."""

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.models.workflow import (
    WorkflowChangeRequest,
    WorkflowChangeRequestStatus,
    WorkflowDefinition,
    WorkflowParam,
    WorkflowParamsPayload,
    WorkflowParamStatus,
    WorkflowSignature,
    WorkflowVersion,
    WorkflowVersionStatus,
    utc_now,
)
from src.services.db import Base


@pytest.fixture
def db_session():
    """Provides a fresh SQLite in-memory database with all tables created."""
    engine = create_engine("sqlite:///:memory:")
    # Enable foreign keys on SQLite
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys = ON;"))
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_workflow_tables_are_registered_and_createable(db_session: Session):
    """Ensure all required workflow tables exist."""
    engine = db_session.get_bind()
    tables = set(inspect(engine).get_table_names())
    expected = {
        "workflow_definition",
        "workflow_version",
        "workflow_change_request",
        "workflow_signature",
        "workflow_param",
    }
    assert expected <= tables


def test_workflow_models_have_required_constraints():
    """Verify column nullability, indexes, and unique constraints."""
    # WorkflowChangeRequest
    assert WorkflowChangeRequest.__table__.c.version_id.nullable is False
    assert WorkflowChangeRequest.__table__.c.submitted_by.nullable is False
    assert WorkflowChangeRequest.__table__.c.summary.nullable is False

    # WorkflowSignature
    assert WorkflowSignature.__table__.c.request_id.nullable is False
    assert WorkflowSignature.__table__.c.approver_id.nullable is False
    assert WorkflowSignature.__table__.c.role.nullable is False
    assert any(c.name == "uq_workflow_signature_request_approver" for c in WorkflowSignature.__table__.constraints)

    # WorkflowParam
    assert WorkflowParam.__table__.c.payload.nullable is False
    assert WorkflowParam.__table__.c.created_by.nullable is False
    assert any(c.name == "uq_workflow_param_version" for c in WorkflowParam.__table__.constraints)

    # WorkflowVersion
    assert WorkflowVersion.__table__.c.workflow_id.nullable is False
    assert WorkflowVersion.__table__.c.authored_by.nullable is False


def test_db_enforces_unique_signature(db_session: Session):
    """Test that DB raises IntegrityError when trying to add duplicate signature for same approver & request."""
    # Setup parent records
    definition = WorkflowDefinition(workflow_id="wf_dup", category="tru_tien_hai_lan", created_at=utc_now())
    db_session.add(definition)
    db_session.flush()

    version = WorkflowVersion(
        version_id="wv_dup_v1",
        workflow_id="wf_dup",
        version=1,
        authored_by="nv_101",
        status=WorkflowVersionStatus.DRAFT,
        created_at=utc_now(),
    )
    db_session.add(version)
    db_session.flush()

    request = WorkflowChangeRequest(
        request_id="CR-TEST-01",
        version_id="wv_dup_v1",
        submitted_by="nv_101",
        summary="Test change",
        status=WorkflowChangeRequestStatus.AWAITING_SIGNATURES,
        submitted_at=utc_now(),
    )
    db_session.add(request)
    db_session.flush()

    # Add 1st signature
    sig1 = WorkflowSignature(
        signature_id="SIG-01",
        request_id="CR-TEST-01",
        approver_id="nv_editor_01",
        role="workflow_editor",
        note="Approved 1",
        signed_at=utc_now(),
    )
    db_session.add(sig1)
    db_session.commit()

    # Try 2nd signature with same approver_id and request_id
    sig2 = WorkflowSignature(
        signature_id="SIG-02",
        request_id="CR-TEST-01",
        approver_id="nv_editor_01",
        role="workflow_editor",
        note="Approved 2 duplicate",
        signed_at=utc_now(),
    )
    db_session.add(sig2)

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_db_enforces_single_active_version_per_workflow(db_session: Session):
    """Test that partial index prevents having 2 ACTIVE versions for the same workflow."""
    definition = WorkflowDefinition(workflow_id="wf_dup", category="tru_tien_hai_lan", created_at=utc_now())
    db_session.add(definition)
    db_session.flush()

    v1 = WorkflowVersion(
        version_id="wv_dup_v1",
        workflow_id="wf_dup",
        version=1,
        authored_by="nv_101",
        status=WorkflowVersionStatus.ACTIVE,
        created_at=utc_now(),
    )
    db_session.add(v1)
    db_session.commit()

    # Trying to insert another ACTIVE version for same workflow_id
    v2 = WorkflowVersion(
        version_id="wv_dup_v2",
        workflow_id="wf_dup",
        version=2,
        authored_by="nv_102",
        status=WorkflowVersionStatus.ACTIVE,
        created_at=utc_now(),
    )
    db_session.add(v2)

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_db_enforces_single_active_change_request_per_version(db_session: Session):
    """Test that partial index prevents having 2 AWAITING_SIGNATURES requests for same version."""
    definition = WorkflowDefinition(workflow_id="wf_dup", category="tru_tien_hai_lan", created_at=utc_now())
    db_session.add(definition)
    db_session.flush()

    version = WorkflowVersion(
        version_id="wv_dup_v1",
        workflow_id="wf_dup",
        version=1,
        authored_by="nv_101",
        status=WorkflowVersionStatus.AWAITING_SIGNATURES,
        created_at=utc_now(),
    )
    db_session.add(version)
    db_session.flush()

    cr1 = WorkflowChangeRequest(
        request_id="CR-01",
        version_id="wv_dup_v1",
        submitted_by="nv_101",
        summary="First request",
        status=WorkflowChangeRequestStatus.AWAITING_SIGNATURES,
        submitted_at=utc_now(),
    )
    db_session.add(cr1)
    db_session.commit()

    cr2 = WorkflowChangeRequest(
        request_id="CR-02",
        version_id="wv_dup_v1",
        submitted_by="nv_102",
        summary="Second request concurrent",
        status=WorkflowChangeRequestStatus.AWAITING_SIGNATURES,
        submitted_at=utc_now(),
    )
    db_session.add(cr2)

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_db_enforces_unique_param_version(db_session: Session):
    """Test that version column in workflow_param is unique."""
    p1 = WorkflowParam(
        param_version_id="PV-01",
        version=1,
        payload={"tier_limits": {}},
        created_by="nv_admin",
        status=WorkflowParamStatus.ACTIVE,
        created_at=utc_now(),
    )
    db_session.add(p1)
    db_session.commit()

    p2 = WorkflowParam(
        param_version_id="PV-02",
        version=1,  # Duplicate version
        payload={"tier_limits": {}},
        created_by="nv_admin",
        status=WorkflowParamStatus.DRAFT,
        created_at=utc_now(),
    )
    db_session.add(p2)

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_workflow_params_pydantic_validation():
    """Test Pydantic validation for WorkflowParamsPayload."""
    valid_payload = {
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
    model = WorkflowParamsPayload.model_validate(valid_payload)
    assert model.tier_limits["L1"].max_amount == 200000
    assert model.tier_limits["L4"].max_amount is None

    # Invalid monotonicity (L2 <= L1)
    invalid_monotonic = dict(valid_payload)
    invalid_monotonic["tier_limits"] = {
        "L1": {"max_amount": 500000},
        "L2": {"max_amount": 200000},  # less than L1
        "L3": {"max_amount": 5000000},
        "L4": {"max_amount": None},
    }
    with pytest.raises(ValueError, match="monotonically"):
        WorkflowParamsPayload.model_validate(invalid_monotonic)

    # Invalid L4 max_amount (not null)
    invalid_l4 = dict(valid_payload)
    invalid_l4["tier_limits"] = {
        "L1": {"max_amount": 200000},
        "L2": {"max_amount": 500000},
        "L3": {"max_amount": 5000000},
        "L4": {"max_amount": 10000000},  # not null
    }
    with pytest.raises(ValueError, match="L4.max_amount must be null"):
        WorkflowParamsPayload.model_validate(invalid_l4)
