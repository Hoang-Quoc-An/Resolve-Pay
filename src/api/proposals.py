from fastapi import APIRouter, BackgroundTasks, Header, HTTPException

from src.middleware.rbac import resolve_approver_credential, verify_token_approver
from src.models.approval import (
    ApproveProposalRequest,
    ExecuteProposalRequest,
    ExecuteProposalResponse,
    ModifyAmountRequest,
    ProposalApprovalResponse,
    RejectProposalRequest,
    RequestMoreInfoRequest,
)
from src.models.schemas import RefundProposal
from src.services.approval_service import (
    approve_proposal,
    build_case_detail,
    execute_proposal,
    get_approver,
    get_proposal,
    modify_proposal_amount,
    reject_proposal,
    request_more_info,
)

router = APIRouter(tags=["Approval Proposals"])


def _execute_after_final_approval(proposal_id: str) -> None:
    """System-owned execution step; failures remain visible for controlled retry."""
    try:
        execute_proposal(proposal_id, idempotency_key=f"approval-execute:{proposal_id}")
    except HTTPException:
        # The execution service records/re-routes controlled failures. A human
        # approval response must not be turned into a transport error afterward.
        return


@router.get("/proposals/{proposal_id}", response_model=RefundProposal)
async def get_proposal_detail_endpoint(proposal_id: str) -> RefundProposal:
    """Lấy thông tin chi tiết của một proposal (GET /proposals/{proposal_id})."""
    proposal = get_proposal(proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")
    return proposal


@router.get("/proposals/{proposal_id}/case")
async def get_case_detail_endpoint(
    proposal_id: str,
    authorization: str | None = Header(None),
) -> dict:
    """Hồ sơ quyết định đầy đủ cho màn S6 (GET /proposals/{proposal_id}/case).

    Chỉ nhân viên đã đăng nhập mới đọc được: hồ sơ chứa kết luận điều tra, phản
    chứng và trích dẫn nội bộ vốn không dành cho khách hàng.
    """
    credential = resolve_approver_credential(authorization)
    approver = get_approver(credential) if credential else None
    if approver is None:
        raise HTTPException(status_code=401, detail="UNAUTHORIZED_APPROVER")
    return build_case_detail(proposal_id)


@router.post("/proposals/{proposal_id}/approve", response_model=ProposalApprovalResponse)
async def approve_proposal_endpoint(
    proposal_id: str,
    payload: ApproveProposalRequest,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(None),
) -> ProposalApprovalResponse:
    """Phê duyệt đề xuất hoàn tiền (POST /proposals/{proposal_id}/approve)."""
    verified_approver = verify_token_approver(authorization, payload.approver_id)
    response = approve_proposal(
        proposal_id=proposal_id,
        approver_id=verified_approver,
        note=payload.note,
    )
    if response.status.value == "APPROVED":
        background_tasks.add_task(_execute_after_final_approval, proposal_id)
    return response


@router.post("/proposals/{proposal_id}/reject", response_model=ProposalApprovalResponse)
async def reject_proposal_endpoint(
    proposal_id: str,
    payload: RejectProposalRequest,
    authorization: str | None = Header(None),
) -> ProposalApprovalResponse:
    """Từ chối đề xuất hoàn tiền (POST /proposals/{proposal_id}/reject)."""
    verified_approver = verify_token_approver(authorization, payload.approver_id)
    return reject_proposal(
        proposal_id=proposal_id,
        approver_id=verified_approver,
        reason=payload.reason,
    )


@router.post("/proposals/{proposal_id}/modify-amount", response_model=ProposalApprovalResponse)
async def modify_amount_endpoint(
    proposal_id: str,
    payload: ModifyAmountRequest,
    authorization: str | None = Header(None),
) -> ProposalApprovalResponse:
    """Điều chỉnh số tiền đề xuất hoàn (POST /proposals/{proposal_id}/modify-amount)."""
    verified_approver = verify_token_approver(authorization, payload.approver_id)
    return modify_proposal_amount(
        proposal_id=proposal_id,
        approver_id=verified_approver,
        new_amount=payload.new_amount,
        note=payload.note,
    )


@router.post("/proposals/{proposal_id}/request-info", response_model=ProposalApprovalResponse)
async def request_more_info_endpoint(
    proposal_id: str,
    payload: RequestMoreInfoRequest,
    authorization: str | None = Header(None),
) -> ProposalApprovalResponse:
    """Yêu cầu bổ sung thêm thông tin (POST /proposals/{proposal_id}/request-info)."""
    verified_approver = verify_token_approver(authorization, payload.approver_id)
    return request_more_info(
        proposal_id=proposal_id,
        approver_id=verified_approver,
        reason=payload.reason,
    )


@router.post("/internal/proposals/{proposal_id}/execute", response_model=ExecuteProposalResponse)
async def execute_proposal_endpoint(
    proposal_id: str,
    payload: ExecuteProposalRequest,
    x_internal_token: str | None = Header(None),
    authorization: str | None = Header(None),
) -> ExecuteProposalResponse:
    """Thực thi hoàn tiền an toàn (POST /internal/proposals/{proposal_id}/execute)."""
    internal_secret = x_internal_token or (authorization.replace("Bearer ", "").strip() if authorization else None)
    if not internal_secret or internal_secret not in [
        "internal_secret",
        "INTERNAL_SYSTEM_TOKEN",
        "INTERNAL_SERVICE_TOKEN",
    ]:
        raise HTTPException(status_code=401, detail="UNAUTHORIZED_INTERNAL_SERVICE")

    return execute_proposal(
        proposal_id=proposal_id,
        idempotency_key=payload.idempotency_key,
    )


@router.get("/tickets/{ticket_id}/proposal", response_model=RefundProposal)
async def get_ticket_proposal_endpoint(ticket_id: str) -> RefundProposal:
    """Lấy thông tin đề xuất hoàn tiền gắn với ticket (GET /tickets/{ticket_id}/proposal)."""
    from src.services.approval_service import get_proposal_by_ticket

    prop = get_proposal_by_ticket(ticket_id)
    if prop:
        return prop

    raise HTTPException(status_code=404, detail="PROPOSAL_NOT_FOUND")
