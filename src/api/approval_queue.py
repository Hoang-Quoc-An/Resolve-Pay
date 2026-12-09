"""API Endpoint cho hàng chờ phê duyệt (NV3/NV4)."""

import os

from fastapi import APIRouter, Header, HTTPException, Query

from src.middleware.rbac import resolve_approver_credential
from src.models.approval import ApprovalQueueResponse
from src.services.approval_service import get_approval_queue, get_approver, get_manual_review_queue

router = APIRouter(tags=["Approval Queue"])


@router.get("/approval-queue", response_model=ApprovalQueueResponse)
async def get_approval_queue_endpoint(
    tier: str = Query(..., examples=["L3"], description="Cấp phê duyệt cần lọc (L1, L2, L3, L4)"),
    approver_role: str | None = Query(None, description="Legacy test-only role"),
    authorization: str | None = Header(None),
) -> ApprovalQueueResponse:
    """Dashboard hàng chờ phê duyệt theo cấp (GET /approval-queue?tier={tier})."""
    credential = resolve_approver_credential(authorization)
    approver = get_approver(credential) if credential else None
    if approver is None and not (os.getenv("TESTING", "false").lower() == "true" and approver_role):
        raise HTTPException(status_code=401, detail="UNAUTHORIZED_APPROVER")
    verified_role = approver.role.value if approver is not None else approver_role
    return get_approval_queue(
        tier=tier,
        approver_role=verified_role,
    )


@router.get("/approval-queue/manual-review", response_model=ApprovalQueueResponse)
async def get_manual_review_queue_endpoint() -> ApprovalQueueResponse:
    """Hàng chờ xem xét thủ công S8 cho các proposal bị EXECUTION_FAILED (GET /approval-queue/manual-review)."""
    return get_manual_review_queue()
