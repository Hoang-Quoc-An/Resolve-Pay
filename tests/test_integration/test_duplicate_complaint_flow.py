"""G2 integration coverage for Role 2 tools inside the Role 3 engine."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from src.agents.graph import agent
from src.agents.state import TicketState
from src.main import app
from src.models.ticket import Ticket
from src.services.db import SessionLocal

pytestmark = pytest.mark.usefixtures("engine_database")


def _ticket(*, tx_id: str, category: str) -> dict:
    return {
        "ticket_id": f"TCK-G2-{tx_id}",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_882",
        "account_id": "acc_882",
        "tx_id": tx_id,
        "category": category,
        "form_data": {"otp_verified": True, "account_id": "acc_882"},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }


@pytest.mark.asyncio
async def test_gd_3003_duplicate_flow_uses_real_database_and_tools():
    result = await agent.ainvoke(_ticket(tx_id="GD-3003", category="tru_tien_hai_lan"))

    assert result["tx_info"]["status"] == "SUCCESS"
    assert [transaction["tx_id"] for transaction in result["tx_history"]] == [
        "GD-3003",
        "GD-3004",
    ]
    assert result["duplicate_info"] == {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-3004",
        "duplicate_amount": 3200000,
        "source": "internal",
        "time_gap_seconds": 8,
    }
    assert result["classification"] == "trung_lap_ky_thuat"
    assert result["proposal"]["amount"] == result["duplicate_info"]["duplicate_amount"]
    assert result["proposal"]["txn_snapshot"] == {
        "transaction_id": "GD-3003",
        "status": "SUCCESS",
        "amount": 3200000,
        "money_deducted": True,
        "updated_at": "2026-12-05T09:00:00Z",
    }
    assert result["proposal"]["status"] == "AWAITING_APPROVAL"
    assert result["state"] == TicketState.PENDING_APPROVAL.value
    assert "3,200,000 VNĐ" in result["response_message"]
    assert "Đang chờ duyệt" in result["response_message"]


@pytest.mark.asyncio
async def test_partner_tool_is_used_by_engine():
    result = await agent.ainvoke(_ticket(tx_id="GD-2002", category="tien_chua_ve"))

    assert result["tx_info"]["status"] == "PROCESSING"
    assert result["partner_status_info"] == {
        "partner_status": "delayed",
        "eta_hours": 6,
        "partner_reference": "BANK-REF-5521",
    }
    assert result["state"] == TicketState.AWAITING_PARTNER.value


@pytest.mark.asyncio
async def test_fraud_tool_is_used_by_engine():
    result = await agent.ainvoke(_ticket(tx_id="GD-1001-FRAUD", category="chuyen_nham"))

    assert result["fraud_info"] == {
        "fraud_flag": "confirmed",
        "risk_score": "high",
        "reasons": ["counterparty_blacklisted"],
    }
    assert result["state"] == TicketState.ESCALATED_FRAUD.value


def test_server_health_checks_database_readiness():
    with TestClient(app) as client:
        assert app.state.database_ready is True
        response = client.get("/health")

    assert app.state.database_ready is False
    assert response.status_code == 200
    assert response.json()["database"] == "ready"


def test_g2_duplicate_flow_runs_end_to_end_through_http_api():
    ticket_id = "TCK-G2-HTTP-GD-3003"

    with TestClient(app) as client:
        dispatch = client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
        detail = client.get(
            f"/api/v1/tickets/{ticket_id}",
            headers={"X-User-Id": "cus_882"},
        )
        proposal = client.get(f"/api/v1/tickets/{ticket_id}/proposal")
        case = client.get(
            f"/api/v1/proposals/{proposal.json()['proposal_id']}/case",
            headers={"Authorization": "Bearer nv_103"},
        )

    assert dispatch.status_code == 200
    assert detail.status_code == 200
    assert detail.json()["classification"] == "trung_lap_ky_thuat"
    assert detail.json()["state"] == TicketState.PENDING_APPROVAL.value
    assert detail.json()["proposal_id"] is not None
    assert proposal.status_code == 200
    assert proposal.json()["amount"] == 3200000
    assert case.status_code == 200
    (initial,) = case.json()["routing_history"]
    assert initial["kind"] == "initial"
    assert initial["tier"] == proposal.json()["recommended_tier"]
    assert "3.200.000 đồng" in initial["reasons"][0]
    assert proposal.json()["status"] == "AWAITING_APPROVAL"
    assert proposal.json()["evidence"] == ["matched_tx_GD-3004", "internal_dup_confirmed"]


def test_v1_real_upstream_seam_auth_complaint_engine_and_proposal():
    """The integrated V1 path must create its own ticket and proposal, not use seed IDs."""
    from src.models.ledger import LedgerEntry
    from src.models.transaction import Transaction

    with SessionLocal.begin() as db:
        db.execute(
            delete(Ticket).where(
                Ticket.customer_id == "cus_882",
                Ticket.tx_id == "GD-3003",
                Ticket.category == "tru_tien_hai_lan",
            )
        )
        db.execute(
            delete(Transaction).where(
                Transaction.owner_id == "cus_882",
                Transaction.tx_id.not_in(
                    [
                        "GD-1001",
                        "GD-2002",
                        "GD-3003",
                        "GD-3004",
                        "GD-4001",
                        "GD-4002-HOLD",
                        "GD-5005",
                        "GD-6006",
                        "GD-7007",
                        "GD-1101",
                        "GD-1102-MATCH",
                        "GD-1103-DISTRACTOR",
                        "GD-1212-HIGH-VALUE",
                        "GD-1313-STATE-CHANGE",
                        "GD-EXT-01",
                        "GD-EXT-02",
                        "GD-PARTNER-ON-TIME",
                        "GD-PARTNER-FAILED",
                        "GD-PARTNER-TIMEOUT",
                        "GD-1010-EXPIRED",
                    ]
                ),
            )
        )

        db.execute(delete(LedgerEntry).where(LedgerEntry.tx_id == "GD-3003"))

    with TestClient(app) as client:
        auth = client.post(
            "/api/v1/auth/verify",
            json={"phone_number": "0901234567", "otp": "482910"},
        )
        assert auth.status_code == 200
        token = auth.json()["session_token"]
        headers = {"Authorization": f"Bearer {token}"}

        recent = client.get("/api/v1/accounts/acc_882/recent-transactions", headers=headers)
        assert recent.status_code == 200
        assert "GD-3003" in {item["tx_id"] for item in recent.json()["transactions"]}

        complaint = client.post(
            "/api/v1/complaints",
            headers=headers,
            json={
                "category": "tru_tien_hai_lan",
                "reason_code": "trung_2_lan_cung_don",
                "tx_id": "GD-3003",
                "note": "Khách chỉ thanh toán một lần.",
                "attachment": [],
            },
        )
        assert complaint.status_code == 200
        ticket_id = complaint.json()["ticket_id"]
        assert not ticket_id.startswith("TCK-DEMO")

        dispatch = client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
        assert dispatch.status_code == 200

        proposal = client.get(f"/api/v1/tickets/{ticket_id}/proposal")
        assert proposal.status_code == 200
        body = proposal.json()
        assert body["ticket_id"] == ticket_id
        assert body["txn_snapshot"]["transaction_id"] == "GD-3003"
        assert body["txn_snapshot"]["status"] == "SUCCESS"
        assert body["txn_snapshot"]["money_deducted"] is True

        approver_by_tier = {"L1": "nv_101", "L2": "nv_102", "L3": "nv_103", "L4": "nv_104"}
        tier = body["recommended_tier"]
        approver_id = approver_by_tier[tier]
        approval = client.post(
            f"/api/v1/proposals/{body['proposal_id']}/approve",
            headers={"Authorization": f"Bearer {approver_id}"},
            json={"approver_id": approver_id, "note": "Đã đối chiếu đủ evidence và snapshot."},
        )
        assert approval.status_code == 200

        if tier == "L4":
            second = client.post(
                f"/api/v1/proposals/{body['proposal_id']}/approve",
                headers={"Authorization": "Bearer nv_105"},
                json={"approver_id": "nv_105", "note": "Chữ ký L4 độc lập thứ hai."},
            )
            assert second.status_code == 200

        executed = client.get(f"/api/v1/tickets/{ticket_id}/proposal")
        detail = client.get(f"/api/v1/tickets/{ticket_id}", headers=headers)
        assert executed.json()["status"] == "EXECUTED"
        assert detail.json()["state"] == "EXECUTED"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario,expected", [("normal", "PENDING_HUMAN_REVIEW"), ("double_click", "PENDING_APPROVAL")]
)
async def test_external_payment_evidence_flow(engine_database, monkeypatch, scenario, expected):
    from types import SimpleNamespace
    from sqlalchemy.orm import Session
    from src.api import payments

    monkeypatch.setattr(payments, "get_settings", lambda: SimpleNamespace(enable_fault_injection=True))
    with Session(engine_database) as db:
        request = payments.PaymentRequest(
            idempotency_key="external-pay",
            merchant_id="m_ext_01",
            amount=100000,
            reference_code="order-example",
            scenario=scenario,
        )
        payment = payments.create_payment(request, "cus_882", db)
    result = await agent.ainvoke(_ticket(tx_id=payment.tx_id, category="tru_tien_hai_lan"))
    assert result["state"] == expected
    if scenario == "double_click":
        assert result["proposal"]["amount"] == 100000
    else:
        assert not result.get("proposal")
