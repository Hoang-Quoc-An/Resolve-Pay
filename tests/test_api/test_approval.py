"""Integration tests cho REST API Phê duyệt và An toàn Phân quyền (NV3/NV4)."""

import pytest
from fastapi.testclient import TestClient

from src.agents.state import ProposalStatus, RiskScore
from src.main import app
from src.models.schemas import RefundProposal
from src.services.approval_service import clear_approval_store, register_proposal

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_and_teardown():
    clear_approval_store()
    yield
    clear_approval_store()


def test_approve_endpoint_success():
    """Test POST /api/v1/proposals/{proposal_id}/approve thành công với Token hợp lệ."""
    proposal = RefundProposal(
        proposal_id="RP-100",
        ticket_id="TCK-100",
        amount=100000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.post(
        "/api/v1/proposals/RP-100/approve",
        headers={"Authorization": "Bearer nv_101"},
        json={"approver_id": "nv_101", "note": "Dong y hoàn tiền"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["proposal_id"] == "RP-100"
    assert data["status"] == "APPROVED"


def test_approve_endpoint_missing_token_unauthorized():
    """Test POST /api/v1/proposals/{proposal_id}/approve thiếu Token trả 401 UNAUTHORIZED."""
    proposal = RefundProposal(
        proposal_id="RP-101",
        ticket_id="TCK-101",
        amount=100000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.post(
        "/api/v1/proposals/RP-101/approve",
        json={"approver_id": "nv_101", "note": "Dong y hoàn tiền"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "UNAUTHORIZED"


def test_approve_endpoint_token_spoofing_forbidden():
    """Test mạo danh: Token nv_101 nhưng gửi body approver_id=nv_104 trả 403 CANNOT_SPOOF_APPROVER."""
    proposal = RefundProposal(
        proposal_id="RP-102",
        ticket_id="TCK-102",
        amount=6000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L4",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.post(
        "/api/v1/proposals/RP-102/approve",
        headers={"Authorization": "Bearer nv_101"},
        json={"approver_id": "nv_104", "note": "Gia mao approver cap cao"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "CANNOT_SPOOF_APPROVER"


def test_approve_endpoint_insufficient_role():
    """Test POST /api/v1/proposals/{proposal_id}/approve lỗi 403 INSUFFICIENT_ROLE."""
    proposal = RefundProposal(
        proposal_id="RP-200",
        ticket_id="TCK-200",
        amount=3000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L3",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.post(
        "/api/v1/proposals/RP-200/approve",
        headers={"Authorization": "Bearer nv_101"},
        json={"approver_id": "nv_101", "note": "Hop le"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "INSUFFICIENT_ROLE"


def test_reject_endpoint_success():
    """Test POST /api/v1/proposals/{proposal_id}/reject thành công với Token."""
    proposal = RefundProposal(
        proposal_id="RP-300",
        ticket_id="TCK-300",
        amount=250000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L2",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.post(
        "/api/v1/proposals/RP-300/reject",
        headers={"Authorization": "Bearer nv_102"},
        json={"approver_id": "nv_102", "reason": "Khong du bang chung"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "REJECTED"


def test_approval_queue_endpoint():
    """Test GET /api/v1/approval-queue?tier=L2."""
    proposal = RefundProposal(
        proposal_id="RP-400",
        ticket_id="TCK-400",
        amount=250000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L2",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.get(
        "/api/v1/approval-queue?tier=L2",
        headers={"Authorization": "Bearer nv_102"},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["proposals"]) == 1
    assert data["proposals"][0]["proposal_id"] == "RP-400"


def test_approval_queue_insufficient_role():
    """Test GET /api/v1/approval-queue?tier=L4&approver_role=staff_l1 trả 200 OK với can_approve=False (mờ UI S5)."""
    proposal = RefundProposal(
        proposal_id="RP-500",
        ticket_id="TCK-500",
        amount=6000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L4",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    response = client.get("/api/v1/approval-queue?tier=L4&approver_role=staff_l1")
    assert response.status_code == 200
    data = response.json()
    assert len(data["proposals"]) >= 1
    assert all(item["can_approve"] is False for item in data["proposals"])


def test_internal_execute_rejects_employee_tokens():
    """Test POST /api/v1/internal/proposals/{id}/execute từ chối token nhân viên (nv_101) và chỉ nhận internal system token."""
    from datetime import UTC, datetime
    from decimal import Decimal

    from sqlalchemy import delete

    from src.models.ledger import LedgerEntry
    from src.models.transaction import Transaction, TransactionStatus
    from src.services.db import SessionLocal

    with SessionLocal.begin() as session:
        session.execute(delete(LedgerEntry).where(LedgerEntry.tx_id == "GD-INT-01"))
        tx = session.get(Transaction, "GD-INT-01")
        if not tx:
            session.add(
                Transaction(
                    tx_id="GD-INT-01",
                    owner_id="cus_882",
                    counterparty_id="cus_910",
                    status=TransactionStatus.SUCCESS,
                    amount=Decimal(450000),
                    money_deducted=True,
                    created_at=datetime(2026, 7, 30, 10, 0, 0, tzinfo=UTC),
                )
            )

    proposal = RefundProposal(
        proposal_id="RP-INT-01",
        ticket_id="TCK-INT-01",
        amount=100000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.APPROVED,
        txn_snapshot={
            "transaction_id": "GD-INT-01",
            "status": "SUCCESS",
            "amount": 450000,
            "money_deducted": True,
            "updated_at": "2026-12-01T10:00:00Z",
        },
    )
    from src.services.state_machine import ticket_repo

    ticket_repo.save_ticket("TCK-INT-01", {"ticket_id": "TCK-INT-01", "customer_id": "cus_882"})
    register_proposal(proposal)

    # 1. Gọi bằng token nhân viên nv_101 -> Bị từ chối 401
    res_emp = client.post(
        "/api/v1/internal/proposals/RP-INT-01/execute",
        headers={"Authorization": "Bearer nv_101"},
        json={"idempotency_key": "IDEM-INT-01"},
    )
    assert res_emp.status_code == 401
    assert res_emp.json()["detail"] == "UNAUTHORIZED_INTERNAL_SERVICE"

    # 2. Gọi bằng token hệ thống nội bộ -> Cho phép thành công 200
    res_sys = client.post(
        "/api/v1/internal/proposals/RP-INT-01/execute",
        headers={"X-Internal-Token": "INTERNAL_SYSTEM_TOKEN"},
        json={"idempotency_key": "IDEM-INT-01"},
    )
    assert res_sys.status_code == 200
    assert res_sys.json()["status"] == "EXECUTED"


def test_staff_explanation_uses_policy_at_decision_time(monkeypatch):
    from src.services.workflow_param_service import DEFAULT_PARAMS_PAYLOAD, workflow_param_service

    params = workflow_param_service.validate_payload(DEFAULT_PARAMS_PAYLOAD)
    params.tier_limits["L1"].max_amount = 400000
    monkeypatch.setattr(workflow_param_service, "active_routing_params", lambda: (params, "historical-policy"))
    proposal = RefundProposal(
        proposal_id="RP-policy", ticket_id="T-policy", amount=350000, option="refund", fraud_flag="suspected"
    )
    register_proposal(proposal)
    params.tier_limits["L1"].max_amount = 200000
    route = "/api/v1/proposals/RP-policy"
    response = client.get(route + "/case", headers={"Authorization": "Bearer nv_103"})
    assert response.status_code == 200
    (event,) = response.json()["routing_history"]
    assert event["tier"] == "L3" and event["param_version_id"] == "historical-policy"
    assert "400.000 đồng" in event["reasons"][0]
    assert "nghi ngờ gian lận" in event["reasons"][1]
    assert client.get(route + "/case").status_code == 401
    assert "routing_history" not in client.get(route).json()
