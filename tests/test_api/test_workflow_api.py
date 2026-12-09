"""Integration tests for Workflow REST API endpoints and RBAC capabilities (Giai đoạn 3)."""

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.models.approval import Approver, ApproverRole
from src.models.workflow import (
    WorkflowChangeRequest,
    WorkflowDefinition,
    WorkflowParam,
    WorkflowSignature,
    WorkflowVersion,
    WorkflowVersionStatus,
)
from src.services.approval_service import add_approver, clear_approval_store
from src.services.auth_service import StaffAuthService
from src.services.db import SessionLocal
from src.services.workflow_repository import workflow_repository

client = TestClient(app)


def _clean_workflow_db():
    with SessionLocal() as session:
        for model in (WorkflowSignature, WorkflowChangeRequest, WorkflowVersion, WorkflowDefinition, WorkflowParam):
            session.query(model).delete()
        session.commit()


@pytest.fixture(autouse=True)
def setup_api_test():
    clear_approval_store()
    _clean_workflow_db()

    add_approver(Approver(approver_id="nv_editor", full_name="Editor", role=ApproverRole.WORKFLOW_EDITOR))
    add_approver(Approver(approver_id="nv_103", full_name="L3 Lead", role=ApproverRole.STAFF_L3))
    add_approver(Approver(approver_id="nv_104", full_name="L4 Approver 1", role=ApproverRole.STAFF_L4))
    add_approver(Approver(approver_id="nv_105", full_name="L4 Approver 2", role=ApproverRole.STAFF_L4))
    add_approver(Approver(approver_id="nv_101", full_name="L1 Staff", role=ApproverRole.STAFF_L1))
    add_approver(Approver(approver_id="nv_sec", full_name="Sec", role=ApproverRole.SECURITY_OFFICER))

    workflow_repository.create_definition("wf_test", "chuyen_nham_tai_khoan")

    yield

    clear_approval_store()
    _clean_workflow_db()


def test_api_submit_workflow_exact_response_format():
    """Test POST /workflow/versions/{id}/submit returns exact response contract."""
    workflow_repository.create_version(
        version_id="WV-0002",
        workflow_id="wf_test",
        version=2,
        authored_by="nv_103",
        status=WorkflowVersionStatus.DRY_RUN_DONE,
    )

    response = client.post(
        "/workflow/versions/WV-0002/submit",
        headers={"Authorization": "Bearer nv_103"},
        json={"summary": "Submit contract test"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["version_id"] == "WV-0002"
    assert data["status"] == "AWAITING_SIGNATURES"
    assert "request_id" in data


def test_api_approve_extracts_actor_from_signed_jwt():
    """Test POST /workflow/versions/{id}/approve takes identity from signed token, not body."""
    workflow_repository.create_version(
        version_id="wv_jwt_01",
        workflow_id="wf_test",
        version=1,
        authored_by="nv_103",
        status=WorkflowVersionStatus.DRY_RUN_DONE,
    )
    client.post(
        "/workflow/versions/wv_jwt_01/submit",
        headers={"Authorization": "Bearer nv_103"},
        json={"summary": "Ready for approve"},
    )

    # Issue signed staff token for nv_104 (staff_l4)
    token, _ = StaffAuthService.issue_session(approver_id="nv_104", role="staff_l4")

    response = client.post(
        "/workflow/versions/wv_jwt_01/approve",
        headers={"Authorization": f"Bearer {token}"},
        json={"note": "Đã kiểm tra dry-run và phạm vi thay đổi"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["signed_by"] == "nv_104"
    assert data["signatures_count"] == 1


def test_api_rbac_staff_l3_cannot_sign():
    """RBAC check: staff_l3 cannot sign change requests (403)."""
    workflow_repository.create_version(
        version_id="wv_l3_sign",
        workflow_id="wf_test",
        version=1,
        authored_by="nv_editor",
        status=WorkflowVersionStatus.DRY_RUN_DONE,
    )
    client.post(
        "/workflow/versions/wv_l3_sign/submit",
        headers={"Authorization": "Bearer nv_editor"},
        json={"summary": "Ready"},
    )

    # nv_103 (staff_l3) attempts to sign
    response = client.post(
        "/workflow/versions/wv_l3_sign/approve",
        headers={"Authorization": "Bearer nv_103"},
        json={"note": "L3 tries to approve"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "INSUFFICIENT_ROLE"


def test_api_rbac_workflow_editor_cannot_activate():
    """RBAC check: workflow_editor cannot activate versions (403)."""
    workflow_repository.create_version(
        version_id="wv_act_editor",
        workflow_id="wf_test",
        version=1,
        authored_by="nv_103",
        status=WorkflowVersionStatus.DRY_RUN_DONE,
    )
    client.post(
        "/workflow/versions/wv_act_editor/submit",
        headers={"Authorization": "Bearer nv_103"},
        json={"summary": "Ready"},
    )
    client.post(
        "/workflow/versions/wv_act_editor/approve",
        headers={"Authorization": "Bearer nv_editor"},
        json={"note": "Editor sign"},
    )
    client.post(
        "/workflow/versions/wv_act_editor/approve",
        headers={"Authorization": "Bearer nv_104"},
        json={"note": "L4 sign"},
    )

    # nv_editor attempts to activate -> 403
    response = client.post(
        "/workflow/versions/wv_act_editor/activate",
        headers={"Authorization": "Bearer nv_editor"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "INSUFFICIENT_ROLE"


def test_api_rbac_security_officer_cannot_sign_but_can_rollback():
    """RBAC check: security_officer cannot sign, but can rollback."""
    # 1. security_officer tries to sign -> 403
    workflow_repository.create_version(
        version_id="wv_sec_test",
        workflow_id="wf_test",
        version=1,
        authored_by="nv_103",
        status=WorkflowVersionStatus.DRY_RUN_DONE,
    )
    client.post(
        "/workflow/versions/wv_sec_test/submit",
        headers={"Authorization": "Bearer nv_103"},
        json={"summary": "Ready"},
    )
    sign_res = client.post(
        "/workflow/versions/wv_sec_test/approve",
        headers={"Authorization": "Bearer nv_sec"},
        json={"note": "Sec officer sign"},
    )
    assert sign_res.status_code == 403
    assert sign_res.json()["detail"] == "INSUFFICIENT_ROLE"

    # 2. security_officer performs rollback on active versions -> 200 OK
    workflow_repository.create_version("wv_rb_1", "wf_test", 2, "nv_103", status=WorkflowVersionStatus.SUPERSEDED)
    workflow_repository.create_version("wv_rb_2", "wf_test", 3, "nv_103", status=WorkflowVersionStatus.ACTIVE)

    rollback_res = client.post(
        "/workflow/versions/wv_rb_1/rollback",
        headers={"Authorization": "Bearer nv_sec"},
        json={"note": "Rollback do phát hiện tỷ lệ phân loại sai tăng bất thường"},
    )
    assert rollback_res.status_code == 200
    assert rollback_res.json()["rolled_back_to_version_id"] == "wv_rb_1"


def test_api_rbac_workflow_editor_cannot_rollback():
    """RBAC check: workflow_editor cannot rollback (403)."""
    workflow_repository.create_version("wv_rb_1b", "wf_test", 4, "nv_103", status=WorkflowVersionStatus.SUPERSEDED)
    workflow_repository.create_version("wv_rb_2b", "wf_test", 5, "nv_103", status=WorkflowVersionStatus.ACTIVE)

    response = client.post(
        "/workflow/versions/wv_rb_1b/rollback",
        headers={"Authorization": "Bearer nv_editor"},
        json={"note": "Editor rollback attempt"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "INSUFFICIENT_ROLE"


def test_api_unauthorized_missing_or_invalid_token():
    """Test missing or invalid token returns 401 UNAUTHORIZED."""
    res_no_token = client.post("/workflow/versions/wv_none/submit", json={"summary": "no token"})
    assert res_no_token.status_code == 401
    assert res_no_token.json()["detail"] == "UNAUTHORIZED"

    res_invalid_token = client.post(
        "/workflow/versions/wv_none/submit",
        headers={"Authorization": "Bearer invalid_random_token_123"},
        json={"summary": "bad token"},
    )
    assert res_invalid_token.status_code == 401


def test_api_workflow_params_creates_draft_only():
    """Test POST /workflow/params creates DRAFT version only, not directly activated."""
    new_params = {
        "params": {
            "tier_limits": {
                "L1": {"max_amount": 300000},
                "L2": {"max_amount": 700000},
                "L3": {"max_amount": 7000000},
                "L4": {"max_amount": None},
            },
            "approval_sla_business_hours": {"L1": 2, "L2": 4, "L3": 8, "L4": 16},
            "duplicate_window_seconds": 600,
            "velocity_threshold": 3,
            "velocity_lookback_days": 30,
        }
    }

    res = client.post(
        "/workflow/params",
        headers={"Authorization": "Bearer nv_editor"},
        json=new_params,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "DRAFT"
    assert data["created_by"] == "nv_editor"

    # Verify GET /workflow/params requires authorization
    unauth_res = client.get("/workflow/params")
    assert unauth_res.status_code == 401

    # Verify active params are still the default, not the new draft
    active_res = client.get("/workflow/params", headers={"Authorization": "Bearer nv_editor"})
    assert active_res.status_code == 200
    assert active_res.json()["params"]["tier_limits"]["L1"]["max_amount"] == 200000
