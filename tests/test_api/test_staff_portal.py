"""Cổng nhân viên: đăng nhập ký token, hồ sơ, và hồ sơ quyết định S6."""

import pytest
from fastapi.testclient import TestClient

from src.agents.state import FraudFlag, ProposalStatus, RiskScore
from src.main import app
from src.models.approval import Approver, ApproverRole
from src.models.schemas import RefundProposal
from src.services.approval_service import add_approver, clear_approval_store, register_proposal
from src.services.auth_service import StaffAuthService
from src.services.state_machine import ticket_repo

STAFF_PASSCODE = "resolvepay-demo"


@pytest.fixture
def client() -> TestClient:
    clear_approval_store()
    add_approver(Approver(approver_id="nv_103", full_name="Le Van L3", role=ApproverRole.STAFF_L3))
    add_approver(Approver(approver_id="nv_101", full_name="Nguyen Van L1", role=ApproverRole.STAFF_L1))
    with TestClient(app) as test_client:
        yield test_client
    clear_approval_store()


@pytest.fixture
def seeded_case() -> RefundProposal:
    ticket_repo.save_ticket(
        "TCK-STAFF-01",
        {
            "ticket_id": "TCK-STAFF-01",
            "customer_id": "cus_882",
            "category": "tru_tien_hai_lan",
            "classification": "trung_lap_ky_thuat",
            "state": "PENDING_APPROVAL",
            "evidence": ["matched_tx_GD-3004"],
        },
    )
    proposal = RefundProposal(
        proposal_id="RP-STAFF-01",
        ticket_id="TCK-STAFF-01",
        amount=3200000,
        option="hoan_tien_giao_dich_trung",
        risk_score=RiskScore.LOW,
        fraud_flag=FraudFlag.NONE,
        clause_code="SOP-DUP-INTERNAL",
        txn_snapshot={"transaction_id": "GD-3003", "money_deducted": True, "updated_at": "2026-08-05T09:00:00Z"},
        recommended_tier="L3",
        status=ProposalStatus.AWAITING_APPROVAL,
        evidence=["matched_tx_GD-3004"],
    )
    register_proposal(proposal)
    return proposal


def _login(client: TestClient, approver_id: str = "nv_103") -> str:
    response = client.post(
        "/api/v1/auth/staff/login",
        json={"approver_id": approver_id, "passcode": STAFF_PASSCODE},
    )
    assert response.status_code == 200
    return response.json()["session_token"]


def test_staff_login_returns_signed_token_and_profile(client: TestClient):
    response = client.post(
        "/api/v1/auth/staff/login",
        json={"approver_id": "nv_103", "passcode": STAFF_PASSCODE},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["profile"] == {
        "approver_id": "nv_103",
        "full_name": "Le Van L3",
        "role": "staff_l3",
        "tier": "L3",
        "role_level": 3,
    }
    assert StaffAuthService.approver_id_from_token(body["session_token"]) == "nv_103"


def test_staff_login_rejects_wrong_passcode(client: TestClient):
    response = client.post(
        "/api/v1/auth/staff/login",
        json={"approver_id": "nv_103", "passcode": "sai-mat-khau"},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["error_code"] == "INVALID_STAFF_CREDENTIALS"


def test_staff_login_rejects_unknown_approver(client: TestClient):
    response = client.post(
        "/api/v1/auth/staff/login",
        json={"approver_id": "nv_khong_ton_tai", "passcode": STAFF_PASSCODE},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["error_code"] == "UNKNOWN_APPROVER"


def test_staff_me_resolves_signed_token(client: TestClient):
    token = _login(client)
    response = client.get("/api/v1/auth/staff/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["approver_id"] == "nv_103"


def test_staff_me_requires_credential(client: TestClient):
    assert client.get("/api/v1/auth/staff/me").status_code == 401


def test_signed_token_authorises_approval_queue(client: TestClient, seeded_case: RefundProposal):
    token = _login(client)
    response = client.get("/api/v1/approval-queue?tier=L3", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    items = {item["proposal_id"]: item for item in response.json()["proposals"]}
    seeded = items["RP-STAFF-01"]
    assert seeded["customer_id"] == "cus_882"
    assert seeded["category"] == "tru_tien_hai_lan"
    assert seeded["classification"] == "trung_lap_ky_thuat"
    assert seeded["can_approve"] is True


def test_lower_tier_cannot_approve_higher_tier_queue(client: TestClient, seeded_case: RefundProposal):
    token = _login(client, "nv_101")
    response = client.get("/api/v1/approval-queue?tier=L3", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    items = {item["proposal_id"]: item for item in response.json()["proposals"]}
    assert items["RP-STAFF-01"]["can_approve"] is False


def test_case_detail_returns_real_context(client: TestClient, seeded_case: RefundProposal):
    token = _login(client)
    response = client.get(
        f"/api/v1/proposals/{seeded_case.proposal_id}/case",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["proposal"]["proposal_id"] == "RP-STAFF-01"
    assert body["ticket"]["customer_id"] == "cus_882"
    assert body["ticket"]["classification"] == "trung_lap_ky_thuat"
    assert body["policy"]["clause_code"] == "SOP-DUP-INTERNAL"
    assert body["policy"]["citation_internal"]
    assert body["risk_factors"], "phản chứng phải luôn có ít nhất một mục"
    assert isinstance(body["timeline"], list)


def test_case_detail_requires_staff_credential(client: TestClient, seeded_case: RefundProposal):
    response = client.get(f"/api/v1/proposals/{seeded_case.proposal_id}/case")
    assert response.status_code == 401


def test_case_detail_flags_fraud_as_counter_evidence(client: TestClient):
    ticket_repo.save_ticket(
        "TCK-STAFF-02",
        {"ticket_id": "TCK-STAFF-02", "customer_id": "cus_777", "state": "PENDING_APPROVAL"},
    )
    register_proposal(
        RefundProposal(
            proposal_id="RP-STAFF-02",
            ticket_id="TCK-STAFF-02",
            amount=8000000,
            option="hoan_tien_giao_dich_trung",
            risk_score=RiskScore.HIGH,
            fraud_flag=FraudFlag.SUSPECTED,
            recommended_tier="L4",
            status=ProposalStatus.AWAITING_APPROVAL,
        )
    )
    token = _login(client)

    body = client.get(
        "/api/v1/proposals/RP-STAFF-02/case",
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    labels = [factor["label"] for factor in body["risk_factors"]]
    assert "Tín hiệu gian lận" in labels
    assert "Điểm rủi ro cao" in labels


def test_audit_trail_requires_supervisory_role(client: TestClient, seeded_case: RefundProposal, monkeypatch):
    """Audit trail từng mặc định là admin khi không gửi header — nay phải có phiên hợp lệ."""
    monkeypatch.setenv("TESTING", "false")

    anonymous = client.get(f"/api/v1/tickets/{seeded_case.ticket_id}/audit")
    assert anonymous.status_code == 401

    l3_token = _login(client)
    forbidden = client.get(
        f"/api/v1/tickets/{seeded_case.ticket_id}/audit",
        headers={"Authorization": f"Bearer {l3_token}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["error_code"] == "INSUFFICIENT_ROLE"


def test_audit_trail_allows_l4_and_security(client: TestClient, seeded_case: RefundProposal, monkeypatch):
    add_approver(Approver(approver_id="nv_104", full_name="Pham Van L4", role=ApproverRole.STAFF_L4))
    add_approver(Approver(approver_id="nv_sec", full_name="An Ninh", role=ApproverRole.SECURITY_OFFICER))
    monkeypatch.setenv("TESTING", "false")

    for approver_id in ("nv_104", "nv_sec"):
        token = _login(client, approver_id)
        response = client.get(
            f"/api/v1/tickets/{seeded_case.ticket_id}/audit",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, approver_id
        assert response.json()["ticket_id"] == seeded_case.ticket_id


def test_executed_ticket_does_not_show_stale_investigation_message(client: TestClient):
    """Sau khi thực thi, khách không được đọc lại câu 'đang chờ duyệt' của chặng điều tra."""
    ticket_repo.save_ticket(
        "TCK-STALE-01",
        {
            "ticket_id": "TCK-STALE-01",
            "customer_id": "cus_882",
            "category": "tru_tien_hai_lan",
            "state": "EXECUTED",
            "response_message": "Đề xuất đang được chuyển đến nhân viên kiểm duyệt. Trạng thái hiện tại: Đang chờ duyệt.",
        },
    )

    body = client.get(
        "/api/v1/tickets/TCK-STALE-01",
        headers={"X-User-Id": "cus_882"},
    ).json()

    assert body["state_label"] == "Đã hoàn tiền thành công về ví của quý khách."
    assert body["response_message"] is None


def test_in_flight_ticket_keeps_its_investigation_message(client: TestClient):
    ticket_repo.save_ticket(
        "TCK-STALE-02",
        {
            "ticket_id": "TCK-STALE-02",
            "customer_id": "cus_882",
            "category": "tru_tien_hai_lan",
            "state": "PENDING_APPROVAL",
            "response_message": "Đề xuất đang chờ bộ phận kiểm soát phê duyệt.",
        },
    )

    body = client.get(
        "/api/v1/tickets/TCK-STALE-02",
        headers={"X-User-Id": "cus_882"},
    ).json()

    assert body["response_message"] == "Đề xuất đang chờ bộ phận kiểm soát phê duyệt."
