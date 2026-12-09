"""REST API Endpoints for Workflow Operational Parameters (L3 Params).

Endpoints:
- GET  /workflow/params (Lấy tham số ACTIVE)
- POST /workflow/params (Tạo draft/version mới, không kích hoạt trực tiếp)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from src.middleware.rbac import (
    can_edit_workflow,
    can_review_workflow,
    get_authenticated_staff_info,
)
from src.services.workflow_param_service import workflow_param_service

router = APIRouter(prefix="/workflow/params", tags=["Workflow Parameters"])


class CreateParamRequest(BaseModel):
    params: dict[str, Any] = Field(..., description="Payload tham số vận hành L3")
    created_by: str | None = Field(default=None, description="Mã nhân viên (token là nguồn tin cậy)")


@router.get("")
def get_workflow_params(authorization: str | None = Header(None)) -> dict[str, Any]:
    """Lấy cấu hình tham số vận hành L3 đang ACTIVE."""
    actor_id, role = get_authenticated_staff_info(authorization)
    if not can_review_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    active_params = workflow_param_service.get_active_params()
    active_record = workflow_param_service.get_active_param_record()

    return {
        "param_version_id": active_record.param_version_id if active_record else "default",
        "version": active_record.version if active_record else 1,
        "status": active_record.status.value if active_record else "ACTIVE",
        "params": active_params.model_dump(),
        "activated_at": active_record.activated_at.isoformat()
        if active_record and active_record.activated_at
        else None,
    }


@router.post("")
def create_workflow_params(
    payload: CreateParamRequest,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Tạo phiên bản tham số L3 mới (DRAFT). POST chỉ tạo draft/version mới, không kích hoạt trực tiếp."""
    actor_id, role = get_authenticated_staff_info(authorization)

    # Chống mạo danh
    if payload.created_by and payload.created_by != actor_id:
        raise HTTPException(status_code=403, detail="CANNOT_SPOOF_APPROVER")

    # Kiểm tra RBAC
    if not can_edit_workflow(role):
        raise HTTPException(status_code=403, detail="INSUFFICIENT_ROLE")

    record = workflow_param_service.create_param_version(
        raw_payload=payload.params,
        created_by=actor_id,
    )

    return {
        "param_version_id": record.param_version_id,
        "version": record.version,
        "status": record.status.value,
        "created_by": record.created_by,
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }
