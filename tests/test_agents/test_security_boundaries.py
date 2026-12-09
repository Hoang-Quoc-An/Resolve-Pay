"""Kiểm thử Ranh giới Bảo mật & Nguyên tắc Fail-Closed (Security & Fail-Closed Boundaries)."""

import pytest
from fastapi import HTTPException

from src.agents.graph import agent
from src.agents.nodes.decision_nodes import verify_identity_node
from src.agents.state import AgentState, ProposalStatus, RiskScore, TicketState
from src.models.schemas import RefundProposal
from src.services.approval_service import (
    approve_proposal,
    clear_approval_store,
    register_proposal,
)

pytestmark = pytest.mark.usefixtures("engine_database")


@pytest.fixture(autouse=True)
def reset_store():
    clear_approval_store()
    yield
    clear_approval_store()


@pytest.mark.asyncio
async def test_otp_missing_defaults_to_fail_closed():
    """Form khiếu nại không chứa otp_verified -> Mặc định False -> CLOSED (Fail-Closed)."""
    state_empty: AgentState = {
        "ticket_id": "TCK-SEC-01",
        "state": TicketState.NEW.value,
        "form_data": {},
        "activity_logs": [],
    }
    res_empty = await verify_identity_node(state_empty)
    assert res_empty["state"] == TicketState.CLOSED.value
    assert "OTP FAIL" in res_empty["error"]

    state_none: AgentState = {
        "ticket_id": "TCK-SEC-02",
        "state": TicketState.NEW.value,
        "form_data": {"otp_verified": None},
        "activity_logs": [],
    }
    res_none = await verify_identity_node(state_none)
    assert res_none["state"] == TicketState.CLOSED.value
    assert "OTP FAIL" in res_none["error"]


@pytest.mark.asyncio
async def test_unauthenticated_user_id_pdpa_closed():
    """Thiếu authenticated_user_id -> Không mặc định cus_882 -> Lỗi PDPA 403 & CLOSED."""
    state_no_user: AgentState = {
        "ticket_id": "TCK-SEC-03",
        "customer_id": "cus_882",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }
    res = await agent.ainvoke(state_no_user)
    assert res["state"] == TicketState.CLOSED.value
    assert "NOT_OWNER" in res["error"]


@pytest.mark.asyncio
async def test_cross_account_access_blocked():
    """Người dùng cus_HACKER truy cập giao dịch của cus_882 -> Bị chặn 403 NOT_OWNER & CLOSED."""
    state_hacker: AgentState = {
        "ticket_id": "TCK-SEC-04",
        "customer_id": "cus_882",
        "authenticated_user_id": "cus_HACKER",
        "tx_id": "GD-1001",
        "category": "chuyen_nham",
        "form_data": {"otp_verified": True},
        "state": TicketState.NEW.value,
        "activity_logs": [],
    }
    res = await agent.ainvoke(state_hacker)
    assert res["state"] == TicketState.CLOSED.value
    assert "NOT_OWNER" in res["error"]


def test_approval_rbac_insufficient_role_blocked():
    """Staff L1 không được phép duyệt proposal Cấp 3 (L3)."""
    proposal = RefundProposal(
        proposal_id="RP-SEC-L3",
        ticket_id="TCK-SEC-05",
        amount=1000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L3",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    with pytest.raises(HTTPException) as exc_info:
        approve_proposal("RP-SEC-L3", approver_id="nv_101", note="Ghi chu hop le")
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "INSUFFICIENT_ROLE"


def test_approval_note_required_for_l3_l4():
    """Duyệt proposal L3/L4 không truyền note -> Bị ném lỗi 400 NOTE_REQUIRED."""
    proposal = RefundProposal(
        proposal_id="RP-SEC-NOTE",
        ticket_id="TCK-SEC-06",
        amount=1000000,
        option="hoan_tien",
        risk_score=RiskScore.LOW,
        recommended_tier="L3",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    with pytest.raises(HTTPException) as exc_info:
        approve_proposal("RP-SEC-NOTE", approver_id="nv_103", note="")
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "NOTE_REQUIRED"


def test_dual_approval_l4_same_approver_blocked():
    """Cùng 1 nhân viên L4 không được duyệt 2 lượt cho proposal Cấp 4."""
    proposal = RefundProposal(
        proposal_id="RP-SEC-DUAL",
        ticket_id="TCK-SEC-07",
        amount=6000000,
        option="hoan_tien",
        risk_score=RiskScore.MEDIUM,
        recommended_tier="L4",
        status=ProposalStatus.AWAITING_APPROVAL,
    )
    register_proposal(proposal)

    # Lượt 1: nv_104 duyệt thành công
    res1 = approve_proposal("RP-SEC-DUAL", approver_id="nv_104", note="Luot 1 ok")
    assert res1.status == ProposalStatus.AWAITING_SECOND_APPROVAL

    # Lượt 2: nv_104 cố duyệt lại -> Bị ném 400
    with pytest.raises(HTTPException) as exc_info:
        approve_proposal("RP-SEC-DUAL", approver_id="nv_104", note="Luot 2 co tinh trung")
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "DUAL_APPROVAL_DIFFERENT_APPROVER_REQUIRED"

    # Lượt 2: nv_105 (nhân viên L4 khác) duyệt -> Thành công
    res2 = approve_proposal("RP-SEC-DUAL", approver_id="nv_105", note="Luot 2 nv105 ok")
    assert res2.status == ProposalStatus.APPROVED
