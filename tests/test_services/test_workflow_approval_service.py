"""Tests for WorkflowApprovalService (T-WF 100-110 & Invariant I9)."""

import threading

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.models.approval import Approver, ApproverRole
from src.models.workflow import (
    WorkflowChangeRequestStatus,
    WorkflowVersionStatus,
)
from src.services.approval_service import add_approver, clear_approval_store
from src.services.db import Base
from src.services.workflow_approval_service import WorkflowApprovalService
from src.services.workflow_repository import WorkflowRepository


@pytest.fixture
def approval_setup():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    repo = WorkflowRepository(session_factory=session_factory)
    svc = WorkflowApprovalService(repo=repo)

    clear_approval_store()
    # Add test approvers
    add_approver(Approver(approver_id="nv_editor_01", full_name="Editor 1", role=ApproverRole.WORKFLOW_EDITOR))
    add_approver(Approver(approver_id="nv_l3_01", full_name="Lead L3", role=ApproverRole.STAFF_L3))
    add_approver(Approver(approver_id="nv_l4_01", full_name="Compliance L4 1", role=ApproverRole.STAFF_L4))
    add_approver(Approver(approver_id="nv_l4_02", full_name="Compliance L4 2", role=ApproverRole.STAFF_L4))
    add_approver(Approver(approver_id="nv_l1_01", full_name="Staff L1", role=ApproverRole.STAFF_L1))
    add_approver(Approver(approver_id="nv_sec_01", full_name="Security 1", role=ApproverRole.SECURITY_OFFICER))

    # Base definition
    repo.create_definition("wf_dup", "tru_tien_hai_lan")

    yield svc, repo
    engine.dispose()
    clear_approval_store()


def test_twf_100_submit_requires_dryrun_done(approval_setup):
    """T-WF 100: Submit change request requires version in DRY_RUN_DONE state and persisted dry_run_report."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRAFT)

    # 1. Submitting a DRAFT version must fail with 409
    with pytest.raises(HTTPException) as exc:
        svc.submit_change_request(
            version_id="wv_dup_v1",
            submitted_by="nv_editor_01",
            summary="Draft submission",
        )
    assert exc.value.status_code == 409
    assert "INVALID_STATE" in exc.value.detail

    # 2. Version in DRY_RUN_DONE but missing persisted dry_run_report must fail with 400
    repo.create_version(
        "wv_dup_v2",
        "wf_dup",
        2,
        authored_by="nv_editor_01",
        status=WorkflowVersionStatus.DRY_RUN_DONE,
        dry_run_report={},
    )
    with pytest.raises(HTTPException) as exc2:
        svc.submit_change_request(
            version_id="wv_dup_v2",
            submitted_by="nv_editor_01",
            summary="Missing dry run report",
        )
    assert exc2.value.status_code == 400
    assert "MISSING_PERSISTED_DRY_RUN_REPORT" in exc2.value.detail

    # 3. With persisted dry_run_report, submit succeeds
    repo.save_dry_run_result(
        version_id="wv_dup_v2",
        report={"scenarios_evaluated": 50, "divergence_rate": 0.0, "blocking_flags": []},
        blocking_flags=[],
    )
    result = svc.submit_change_request(
        version_id="wv_dup_v2",
        submitted_by="nv_editor_01",
        summary="Valid submission with persisted dry run report",
    )
    assert result.status.value == "AWAITING_SIGNATURES"


def test_twf_101_submit_rejects_red_flags(approval_setup):
    """T-WF 101: Submit rejects versions with blocking red flags (hitl_removed, amount_changed, uncovered, error)."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)

    # 1. hitl_removed
    with pytest.raises(HTTPException) as exc:
        svc.submit_change_request(
            version_id="wv_dup_v1",
            submitted_by="nv_editor_01",
            summary="Removed hitl",
            dryrun_blocking_flags=["hitl_removed"],
        )
    assert exc.value.status_code == 422
    assert "BLOCKING_FLAGS_PRESENT" in exc.value.detail

    # 2. amount_changed in report
    with pytest.raises(HTTPException) as exc:
        svc.submit_change_request(
            version_id="wv_dup_v1",
            submitted_by="nv_editor_01",
            summary="Changed amount",
            dryrun_report={"blocking_flags": ["amount_changed"]},
        )
    assert exc.value.status_code == 422


def test_twf_102_submit_success_transitions_to_awaiting_signatures(approval_setup):
    """T-WF 102: Submitting transitions version and creates change request in AWAITING_SIGNATURES."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)

    cr = svc.submit_change_request(
        version_id="wv_dup_v1",
        submitted_by="nv_editor_01",
        summary="Safe update",
    )
    assert cr.status == WorkflowChangeRequestStatus.AWAITING_SIGNATURES

    wv = repo.get_version("wv_dup_v1")
    assert wv.status == WorkflowVersionStatus.AWAITING_SIGNATURES


def test_twf_103_approve_rejects_author(approval_setup):
    """T-WF 103: Author/submitter cannot sign their own change request."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_editor_01", "Summary")

    # Author tries to approve
    with pytest.raises(HTTPException) as exc:
        svc.approve_version(
            version_id="wv_dup_v1",
            approver_id="nv_editor_01",
            decision="APPROVE",
            note="Self sign",
        )
    assert exc.value.status_code == 403
    assert "CANNOT_APPROVE_OWN_VERSION" in exc.value.detail


def test_twf_104_approve_rejects_insufficient_role(approval_setup):
    """T-WF 104: Roles below workflow_editor (e.g. staff_l1) cannot approve."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_editor_01", "Summary")

    with pytest.raises(HTTPException) as exc:
        svc.approve_version(
            version_id="wv_dup_v1",
            approver_id="nv_l1_01",
            decision="APPROVE",
        )
    assert exc.value.status_code == 403
    assert "INSUFFICIENT_ROLE" in exc.value.detail


def test_twf_105_approve_requires_note_for_l4_and_rejections(approval_setup):
    """T-WF 105: staff_l4 and rejection decisions require note."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_editor_01", "Summary")

    # staff_l4 approves without note -> 400
    with pytest.raises(HTTPException) as exc:
        svc.approve_version(
            version_id="wv_dup_v1",
            approver_id="nv_l4_01",
            decision="APPROVE",
            note="",
        )
    assert exc.value.status_code == 400
    assert "NOTE_REQUIRED" in exc.value.detail


def test_twf_106_approve_rejects_duplicate_signature(approval_setup):
    """T-WF 106: Same approver cannot sign twice."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_editor_01", "Summary")

    # First sign
    svc.approve_version("wv_dup_v1", "nv_l4_01", "APPROVE", note="Approval 1")

    # Second sign by same person
    with pytest.raises(HTTPException) as exc:
        svc.approve_version("wv_dup_v1", "nv_l4_01", "APPROVE", note="Approval 2")
    assert exc.value.status_code == 400
    assert "SIGNATURE_ALREADY_GIVEN" in exc.value.detail


def test_twf_107_approve_rejection_resets_to_draft(approval_setup):
    """T-WF 107: Rejecting change request resets version to DRAFT."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_editor_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_editor_01", "Summary")

    res = svc.approve_version("wv_dup_v1", "nv_l4_01", decision="REJECT", note="Logic needs revision")
    assert res["status"] == WorkflowVersionStatus.DRAFT.value

    wv = repo.get_version("wv_dup_v1")
    assert wv.status == WorkflowVersionStatus.DRAFT


def test_twf_108_twf_109_i9_activate_rules(approval_setup):
    """T-WF 108, 109 & Invariant I9: Activate requires >= 2 distinct signatures with at least 1 staff_l4."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_l3_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_l3_01", "Summary")

    # Case 0: 0 signatures -> 400
    with pytest.raises(HTTPException) as exc:
        svc.activate_version("wv_dup_v1", actor_id="nv_l4_01")
    assert exc.value.status_code == 400
    assert "INSUFFICIENT_SIGNATURES" in exc.value.detail

    # Case 1: 1 signature only
    svc.approve_version("wv_dup_v1", "nv_editor_01", "APPROVE", note="Editor sign")
    with pytest.raises(HTTPException) as exc:
        svc.activate_version("wv_dup_v1", actor_id="nv_l4_01")
    assert exc.value.status_code == 400
    assert "INSUFFICIENT_SIGNATURES" in exc.value.detail

    # Case 2: 2 signatures from 2 distinct persons, including 1 staff_l4
    svc.approve_version("wv_dup_v1", "nv_l4_02", "APPROVE", note="L4 sign")

    # Activation succeeds
    res = svc.activate_version("wv_dup_v1", actor_id="nv_l4_01")
    assert res["status"] == WorkflowVersionStatus.ACTIVE.value

    active = repo.get_active_version("tru_tien_hai_lan")
    assert active.version_id == "wv_dup_v1"


def test_twf_110_activate_supersedes_previous_active(approval_setup):
    """T-WF 110: Activating version 2 supersedes version 1 atomically."""
    svc, repo = approval_setup

    # Setup active v1
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_l3_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_l3_01", "v1")
    svc.approve_version("wv_dup_v1", "nv_editor_01", "APPROVE")
    svc.approve_version("wv_dup_v1", "nv_l4_01", "APPROVE", note="L4 note")
    svc.activate_version("wv_dup_v1", actor_id="nv_l4_01")

    # Setup candidate v2
    repo.create_version("wv_dup_v2", "wf_dup", 2, authored_by="nv_l3_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v2", "nv_l3_01", "v2")
    svc.approve_version("wv_dup_v2", "nv_editor_01", "APPROVE")
    svc.approve_version("wv_dup_v2", "nv_l4_02", "APPROVE", note="L4 note")

    # Activate v2
    res = svc.activate_version("wv_dup_v2", actor_id="nv_l4_01")
    assert res["status"] == WorkflowVersionStatus.ACTIVE.value
    assert res["previous_active_version_id"] == "wv_dup_v1"

    v1 = repo.get_version("wv_dup_v1")
    assert v1.status == WorkflowVersionStatus.SUPERSEDED


def test_rollback_lifecycle_and_security(approval_setup):
    """Rollback requires staff_l4/security_officer, note, and previously active target."""
    svc, repo = approval_setup

    # Setup active v1
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_l3_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_l3_01", "v1")
    svc.approve_version("wv_dup_v1", "nv_editor_01", "APPROVE")
    svc.approve_version("wv_dup_v1", "nv_l4_01", "APPROVE", note="L4 note")
    svc.activate_version("wv_dup_v1", actor_id="nv_l4_01")

    # Setup and activate v2
    repo.create_version("wv_dup_v2", "wf_dup", 2, authored_by="nv_l3_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v2", "nv_l3_01", "v2")
    svc.approve_version("wv_dup_v2", "nv_editor_01", "APPROVE")
    svc.approve_version("wv_dup_v2", "nv_l4_02", "APPROVE", note="L4 note")
    svc.activate_version("wv_dup_v2", actor_id="nv_l4_01")

    # Rollback to v1 without note -> 400
    with pytest.raises(HTTPException) as exc:
        svc.rollback_version("wv_dup_v1", actor_id="nv_sec_01", note="")
    assert exc.value.status_code == 400

    # Rollback by unauthorized role -> 403
    with pytest.raises(HTTPException) as exc:
        svc.rollback_version("wv_dup_v1", actor_id="nv_l1_01", note="Rollback")
    assert exc.value.status_code == 403

    # Successful rollback by security_officer
    res = svc.rollback_version(
        version_id="wv_dup_v1",
        actor_id="nv_sec_01",
        note="Emergency revert to v1",
    )
    assert res["rolled_back_to_version_id"] == "wv_dup_v1"
    assert res["archived_faulty_version_id"] == "wv_dup_v2"

    v1 = repo.get_version("wv_dup_v1")
    v2 = repo.get_version("wv_dup_v2")
    assert v1.status == WorkflowVersionStatus.ACTIVE
    assert v2.status == WorkflowVersionStatus.ARCHIVED


def test_concurrent_approval_thread_safety(approval_setup):
    """Test concurrent approvals on the same change request are thread-safe."""
    svc, repo = approval_setup
    repo.create_version("wv_dup_v1", "wf_dup", 1, authored_by="nv_l3_01", status=WorkflowVersionStatus.DRY_RUN_DONE)
    svc.submit_change_request("wv_dup_v1", "nv_l3_01", "Concurrent test")

    errors = []

    def approve_worker(approver_id, note):
        try:
            svc.approve_version("wv_dup_v1", approver_id, "APPROVE", note=note)
        except Exception as e:
            errors.append(e)

    t1 = threading.Thread(target=approve_worker, args=("nv_editor_01", "Editor 1 note"))
    t2 = threading.Thread(target=approve_worker, args=("nv_l4_01", "L4 1 note"))

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(errors) == 0
    cr = repo.get_active_change_request_by_version("wv_dup_v1")
    sigs = repo.get_signatures_for_request(cr.request_id)
    assert len(sigs) == 2
