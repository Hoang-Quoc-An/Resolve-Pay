"""REST API Endpoints for Configurable Workflow Versions (Role 3).

Endpoints:
- POST /workflow/versions/{version_id}/submit
- POST /workflow/versions/{version_id}/approve
- POST /workflow/versions/{version_id}/activate
- POST /workflow/versions/{version_id}/rollback
- GET  /workflow/versions/{version_id}
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from src.middleware.rbac import (
    can_activate_workflow,
    can_review_workflow,
    can_rollback_workflow,
    can_sign_workflow,
    get_authenticated_staff_info,
)
from src.services.workflow_approval_service import workflow_approval_service
from src.services.workflow_repository import workflow_repository

router = APIRouter(prefix="/workflow/versions", tags=["Workflow Versions"])


class SubmitWorkflowRequest(BaseModel):
    summary: str = Field(default="Workflow version submission", description="Tóm tắt nội dung thay đổi")
    submitted_by: str | None = Field(default=None, description="Mã nhân viên (token là nguồn tin cậy)")
    natural_language_input: str | None = Field(default=None, description="Mô tả tự nhiên nếu từ LLM")
    dryrun_report: dict[str, Any] | None = Field(default=None, description="Báo cáo dry-run diff")
    dryrun_blocking_flags: list[str] | None = Field(default=None, description="Danh sách cờ chặn")


class ApproveWorkflowRequest(BaseModel):
    note: str | None = Field(default=None, description="Ghi chú phê duyệt")
    decision: str = Field(default="APPROVE", description="Quyết định (APPROVE / REJECT)")
    approver_id: str | None = Field(default=None, description="Mã nhân viên (token là nguồn tin cậy)")
    has_orange_flags: bool = Field(default=False, description="Có cờ cam cần staff_l4 duyệt")


class ActivateWorkflowRequest(BaseModel):
    actor_id: str | None = Field(default=None, description="Mã nhân viên (token là nguồn tin cậy)")
    effective_from: str | None = Field(default=None, description="Thời điểm có hiệu lực (ISO8601)")


class RollbackWorkflowRequest(BaseModel):
    note: str = Field(..., description="Lý do rollback bắt buộc")
    actor_id: str | None = Field(default=None, description="Mã nhân viên (token là nguồn tin cậy)")


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------


@router.post("/{version_id}/submit")
def submit_workflow_version(
    version_id: str,
    payload: SubmitWorkflowRequest,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Trình duyệt phiên bản luật (chuyển sang AWAITING_SIGNATURES)."""
    actor_id, role = get_authenticated_staff_info(authorization)

    # Chống giả mạo body khác token
    if payload.submitted_by and payload.submitted_by != actor_id:
        raise HTTPException(status_code=403, detail="CANNOT_SPOOF_APPROVER")

    # Kiểm tra RBAC
    if not can_review_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    cr = workflow_approval_service.submit_change_request(
        version_id=version_id,
        submitted_by=actor_id,
        summary=payload.summary,
        natural_language_input=payload.natural_language_input,
        dryrun_report=payload.dryrun_report,
        dryrun_blocking_flags=payload.dryrun_blocking_flags,
    )

    return {
        "version_id": cr.version_id,
        "status": cr.status.value,
        "request_id": cr.request_id,
    }


@router.post("/{version_id}/approve")
def approve_workflow_version(
    version_id: str,
    payload: ApproveWorkflowRequest,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Ký duyệt hoặc từ chối phiên bản luật (Identity lấy từ Bearer token)."""
    actor_id, role = get_authenticated_staff_info(authorization)

    # Chống giả mạo body khác token
    if payload.approver_id and payload.approver_id != actor_id:
        raise HTTPException(status_code=403, detail="CANNOT_SPOOF_APPROVER")

    # Kiểm tra RBAC: staff_l3 và security_officer không được ký
    if not can_sign_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    return workflow_approval_service.approve_version(
        version_id=version_id,
        approver_id=actor_id,
        decision=payload.decision,
        note=payload.note,
        has_orange_flags=payload.has_orange_flags,
    )


@router.post("/{version_id}/activate")
def activate_workflow_version(
    version_id: str,
    payload: ActivateWorkflowRequest | None = None,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Kích hoạt phiên bản luật khi đủ 2 chữ ký hợp lệ (chỉ staff_l4)."""
    actor_id, role = get_authenticated_staff_info(authorization)

    # Chống giả mạo
    if payload and payload.actor_id and payload.actor_id != actor_id:
        raise HTTPException(status_code=403, detail="CANNOT_SPOOF_APPROVER")

    # Kiểm tra RBAC: workflow_editor không được activate
    if not can_activate_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    effective_from_dt = None
    if payload and payload.effective_from:
        try:
            from datetime import datetime

            effective_from_dt = datetime.fromisoformat(payload.effective_from.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            effective_from_dt = None

    return workflow_approval_service.activate_version(
        version_id=version_id,
        actor_id=actor_id,
        effective_from=effective_from_dt,
    )


@router.post("/{version_id}/rollback")
def rollback_workflow_version(
    version_id: str,
    payload: RollbackWorkflowRequest,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Break-glass rollback về phiên bản từng ACTIVE (staff_l4 hoặc security_officer)."""
    actor_id, role = get_authenticated_staff_info(authorization)

    # Chống giả mạo
    if payload.actor_id and payload.actor_id != actor_id:
        raise HTTPException(status_code=403, detail="CANNOT_SPOOF_APPROVER")

    # Kiểm tra RBAC: staff_l4 hoặc security_officer
    if not can_rollback_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    return workflow_approval_service.rollback_version(
        version_id=version_id,
        actor_id=actor_id,
        note=payload.note,
    )


@router.get("")
def list_workflow_versions(
    workflow_id: str | None = None,
    status: str | None = None,
    authorization: str | None = Header(None),
) -> list[dict[str, Any]]:
    """Liệt kê danh sách phiên bản workflow (yêu cầu quyền staff phù hợp)."""
    actor_id, role = get_authenticated_staff_info(authorization)
    if not can_review_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    from src.models.workflow import WorkflowVersionStatus

    st = None
    if status:
        try:
            st = WorkflowVersionStatus(status)
        except ValueError:
            pass

    versions = workflow_repository.list_versions(workflow_id=workflow_id, status=st)
    results = []
    for wv in versions:
        cr = workflow_repository.get_active_change_request_by_version(wv.version_id)
        sigs = workflow_repository.get_signatures_for_request(cr.request_id) if cr else []
        results.append(
            {
                "version_id": wv.version_id,
                "workflow_id": wv.workflow_id,
                "version": wv.version,
                "status": wv.status.value,
                "authored_by": wv.authored_by,
                "param_version_id": wv.param_version_id,
                "content_hash": wv.content_hash,
                "created_at": wv.created_at.isoformat() if wv.created_at else None,
                "activated_at": wv.activated_at.isoformat() if wv.activated_at else None,
                "change_request_id": cr.request_id if cr else None,
                "signatures_count": len(sigs),
                "dry_run_blocking_flags": wv.dry_run_blocking_flags or [],
                "dry_run_orange_flags": wv.dry_run_orange_flags or [],
            }
        )
    return results


@router.get("/{version_id}")
def get_workflow_version_detail(
    version_id: str,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Xem chi tiết phiên bản workflow, change request, và các chữ ký (yêu cầu RBAC)."""
    actor_id, role = get_authenticated_staff_info(authorization)
    if not can_review_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    wv = workflow_repository.get_version(version_id)
    if not wv:
        raise HTTPException(status_code=404, detail="WORKFLOW_VERSION_NOT_FOUND")

    cr = workflow_repository.get_active_change_request_by_version(version_id)
    signatures = workflow_repository.get_signatures_for_request(cr.request_id) if cr else []

    return {
        "version_id": wv.version_id,
        "workflow_id": wv.workflow_id,
        "version": wv.version,
        "status": wv.status.value,
        "authored_by": wv.authored_by,
        "param_version_id": wv.param_version_id,
        "content_hash": wv.content_hash,
        "source_yaml": wv.source_yaml,
        "dry_run_blocking_flags": wv.dry_run_blocking_flags or [],
        "dry_run_orange_flags": wv.dry_run_orange_flags or [],
        "created_at": wv.created_at.isoformat() if wv.created_at else None,
        "activated_at": wv.activated_at.isoformat() if wv.activated_at else None,
        "change_request": {
            "request_id": cr.request_id,
            "status": cr.status.value,
            "summary": cr.summary,
            "submitted_by": cr.submitted_by,
        }
        if cr
        else None,
        "signatures": [
            {
                "signature_id": s.signature_id,
                "approver_id": s.approver_id,
                "role": s.role,
                "note": s.note,
                "signed_at": s.signed_at.isoformat() if s.signed_at else None,
            }
            for s in signatures
        ],
    }
