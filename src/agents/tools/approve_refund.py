"""Tool approve_refund & execute_refund — API wrapper cho Agent."""

from langchain.tools import tool

from src.services.approval_service import approve_proposal, execute_proposal


@tool
def approve_refund(proposal_id: str, approver_id: str, note: str | None = None) -> dict:
    """Thực hiện phê duyệt đề xuất hoàn tiền."""
    res = approve_proposal(proposal_id=proposal_id, approver_id=approver_id, note=note)
    return res.model_dump()


@tool
def execute_refund(proposal_id: str, idempotency_key: str) -> dict:
    """Thực thi chuyển tiền hoàn trả cho đề xuất đã được phê duyệt."""
    res = execute_proposal(proposal_id=proposal_id, idempotency_key=idempotency_key)
    return res.model_dump()
