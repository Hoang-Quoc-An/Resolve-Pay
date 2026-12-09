"""Kiểm thử Đồng bộ Trạng thái & Chống Concurrency Race Condition."""

import pytest

from src.agents.state import ProposalStatus, RiskScore, TicketState
from src.models.schemas import RefundProposal
from src.services.approval_service import (
    clear_approval_store,
    register_proposal,
)
from src.services.state_machine import ticket_repo


@pytest.fixture(autouse=True)
def reset_store():
    clear_approval_store()
    ticket_repo.clear()
    yield
    clear_approval_store()
    ticket_repo.clear()


@pytest.mark.asyncio
async def test_concurrent_post_tickets_conflict_409(client):
    """Gọi POST /tickets cùng 1 ticket_id liên tiếp -> Request thứ 2 bị ném lỗi 409 ALREADY_PROCESSING."""
    ticket_id = "TCK-RACE-TEST-99"

    res1 = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
    assert res1.status_code == 200

    res2 = await client.post("/api/v1/tickets", json={"ticket_id": ticket_id})
    assert res2.status_code == 409
    assert res2.json()["detail"]["error_code"] == "ALREADY_PROCESSING"


@pytest.mark.asyncio
async def test_approve_proposal_syncs_ticket_state(client):
    """Khi phê duyệt proposal qua HTTP API, trạng thái ticket trong ticket_repo đồng bộ sang APPROVED."""
    ticket_id = "TCK-SYNC-HTTP-01"
    proposal_id = "RP-SYNC-HTTP-01"

    # Giả lập ticket đang ở PENDING_APPROVAL
    ticket_repo.save_ticket(
        ticket_id,
        {
            "ticket_id": ticket_id,
            "customer_id": "cus_882",
            "authenticated_user_id": "cus_882",
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": {"proposal_id": proposal_id, "status": ProposalStatus.AWAITING_APPROVAL.value},
            "activity_logs": [],
        },
    )

    proposal = RefundProposal(
        proposal_id=proposal_id,
        ticket_id=ticket_id,
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    # Approve qua API
    res = await client.post(
        f"/api/v1/proposals/{proposal_id}/approve",
        headers={"Authorization": "Bearer nv_101"},
        json={"approver_id": "nv_101", "note": "Dong y hoan tien"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == ProposalStatus.APPROVED.value

    # Kiểm tra ticket trong ticket_repo
    ticket = ticket_repo.get_ticket(ticket_id)
    assert ticket["state"] == TicketState.APPROVED.value
    assert ticket["proposal"]["status"] == ProposalStatus.APPROVED.value


@pytest.mark.asyncio
async def test_reject_proposal_syncs_ticket_state(client):
    """Khi từ chối proposal qua HTTP API, trạng thái ticket trong ticket_repo đồng bộ sang REJECTED."""
    ticket_id = "TCK-SYNC-HTTP-02"
    proposal_id = "RP-SYNC-HTTP-02"

    ticket_repo.save_ticket(
        ticket_id,
        {
            "ticket_id": ticket_id,
            "customer_id": "cus_882",
            "authenticated_user_id": "cus_882",
            "state": TicketState.PENDING_APPROVAL.value,
            "proposal": {"proposal_id": proposal_id, "status": ProposalStatus.AWAITING_APPROVAL.value},
            "activity_logs": [],
        },
    )

    proposal = RefundProposal(
        proposal_id=proposal_id,
        ticket_id=ticket_id,
        amount=150000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L1",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    # Reject qua API
    res = await client.post(
        f"/api/v1/proposals/{proposal_id}/reject",
        headers={"Authorization": "Bearer nv_101"},
        json={"approver_id": "nv_101", "reason": "Thieu chung tu chi tiet"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == ProposalStatus.REJECTED.value

    # Kiểm tra ticket trong ticket_repo
    ticket = ticket_repo.get_ticket(ticket_id)
    assert ticket["state"] == TicketState.REJECTED.value
    assert ticket["proposal"]["status"] == ProposalStatus.REJECTED.value
