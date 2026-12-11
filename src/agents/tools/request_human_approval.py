"""Tool request_human_approval — Chuyển hồ sơ đề xuất sang trạng thái chờ duyệt (NV3)."""

from fastapi import HTTPException
from langchain.tools import tool

from src.agents.state import ProposalStatus
from src.services.approval_service import get_proposal, route_tier
from src.services.business_days import add_business_days


@tool
def request_human_approval(proposal_id: str) -> dict:
    """Chuyển đề xuất hoàn tiền sang trạng thái chờ con người phê duyệt (AWAITING_APPROVAL)."""
    proposal = get_proposal(proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")

    rec_tier = proposal.recommended_tier or route_tier(
        amount=proposal.amount,
        risk_score=proposal.risk_score,
        fraud_flag=proposal.fraud_flag,
    )
    proposal.recommended_tier = rec_tier

    n_days = 0
    n_hours = 0.0
    if rec_tier == "L1":
        n_hours = 2.0
    elif rec_tier == "L2":
        n_hours = 4.0
    elif rec_tier == "L3":
        n_days = 1
    else:
        n_days = 2

    proposal.sla_deadline = add_business_days(n_days=n_days, n_hours=n_hours)
    proposal.status = ProposalStatus.AWAITING_APPROVAL

    return {
        "status": "success",
        "proposal_id": proposal_id,
        "recommended_tier": rec_tier,
        "sla_deadline": proposal.sla_deadline,
        "proposal_status": proposal.status.value,
    }
