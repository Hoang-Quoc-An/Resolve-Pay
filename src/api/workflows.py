"""API registry workflow — màn W1 đến W4.

Đặc tả: `docs/02-nghiep-vu/02-giao-dich-va-workflow.md` §6.

Ánh xạ lỗi sang HTTP giữ đúng mã trong spec để giao diện hiện được câu chữ
tiếng Việt tương ứng, và để test nghiệm thu bám vào mã chứ không bám vào chuỗi.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.middleware.rbac import get_authenticated_staff_info, require_workflow_permission
from src.services import workflow_registry_service as registry
from src.services.workflow_registry_service import WorkflowRegistryError
from src.services.workflow_validator import validate_workflow

router = APIRouter(prefix="/workflows", tags=["Workflow Registry"])

#: Mã lỗi → HTTP. Spec đặt mã trước, tầng API chỉ dịch.
_STATUS_BY_CODE: dict[str, int] = {
    "WORKFLOW_INVALID": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "SIMULATION_REQUIRED": status.HTTP_409_CONFLICT,
    "NOTE_REQUIRED": status.HTTP_400_BAD_REQUEST,
    "DUAL_SIGNATURE_DIFFERENT_APPROVER_REQUIRED": status.HTTP_400_BAD_REQUEST,
    "INSUFFICIENT_SIGNATURES": status.HTTP_409_CONFLICT,
    "MISSING_L4_SIGNATURE": status.HTTP_409_CONFLICT,
    "TARGET_VERSION_NEVER_ACTIVE": status.HTTP_409_CONFLICT,
    "ALREADY_ACTIVE": status.HTTP_409_CONFLICT,
    "SEMVER_ALREADY_PUBLISHED": status.HTTP_409_CONFLICT,
    "VERSION_ID_CONFLICT": status.HTTP_409_CONFLICT,
    "WORKFLOW_VERSION_NOT_FOUND": status.HTTP_404_NOT_FOUND,
    "DRAFT_NOT_FOUND": status.HTTP_404_NOT_FOUND,
}


def _raise(error: WorkflowRegistryError) -> None:
    detail: dict[str, Any] = {"error_code": error.error_code, "message": error.message}
    if error.findings:
        detail["findings"] = [finding.as_dict() for finding in error.findings]
    raise HTTPException(status_code=_STATUS_BY_CODE.get(error.error_code, 400), detail=detail)


class CreateDraftRequest(BaseModel):
    semver: str = Field(..., examples=["1.1.0"])
    parent_semver: str | None = None


class SaveRulesRequest(BaseModel):
    payload: dict[str, Any]


class SignRequest(BaseModel):
    note: str = Field(..., min_length=1, description="Bắt buộc, không có ngoại lệ")


class RollbackRequest(BaseModel):
    note: str = Field(..., min_length=1)


@router.get("")
async def list_versions(authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """W1 — danh sách version đã phát hành và bản nháp đang soạn."""
    require_workflow_permission(authorization, "workflow.read")
    return {"versions": registry.list_versions(), "drafts": registry.list_drafts()}


@router.get("/intake-schema")
async def intake_schema() -> dict[str, Any]:
    """Schema form tiếp nhận của bản đang `ACTIVE`.

    Không đòi quyền: form khiếu nại của khách đọc endpoint này, và nó chỉ chứa
    danh mục hiển thị chứ không có dữ liệu của ai.
    """
    from src.services.intake_schema_service import public_schema

    return public_schema()


@router.get("/{semver}/rules")
async def get_rules(semver: str, authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """W2 — bảng quyết định của một bản."""
    require_workflow_permission(authorization, "workflow.read")
    try:
        return registry.get_rules(semver)
    except WorkflowRegistryError as error:
        _raise(error)
        raise


@router.post("/drafts", status_code=status.HTTP_201_CREATED)
async def create_draft(
    request: CreateDraftRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Tạo bản nháp. Luôn sao chép từ bản `ACTIVE`, không tạo từ số 0."""
    staff = require_workflow_permission(authorization, "workflow.draft")
    try:
        return registry.create_draft(
            request.semver, staff["approver_id"], parent_semver=request.parent_semver
        ).as_dict()
    except WorkflowRegistryError as error:
        _raise(error)
        raise


@router.put("/{semver}/rules")
async def save_rules(
    semver: str,
    request: SaveRulesRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Lưu rule. Validator chạy mỗi lần lưu — không pass thì không lưu được."""
    staff = require_workflow_permission(authorization, "workflow.draft")
    try:
        return registry.save_rules(semver, request.payload, staff["approver_id"]).as_dict()
    except WorkflowRegistryError as error:
        _raise(error)
        raise


@router.post("/validate")
async def validate(
    request: SaveRulesRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Kiểm 7 quy tắc mà không lưu — dùng cho phản hồi tại chỗ trên W2."""
    require_workflow_permission(authorization, "workflow.read")
    findings = validate_workflow(request.payload)
    return {"valid": not findings, "findings": [finding.as_dict() for finding in findings]}


@router.post("/{semver}/simulate")
async def simulate(semver: str, authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """W3 — replay corpus và dựng diff. Bắt buộc trước khi xin kích hoạt."""
    require_workflow_permission(authorization, "workflow.read")
    try:
        return registry.run_simulation(semver).as_dict()
    except WorkflowRegistryError as error:
        _raise(error)
        raise


@router.post("/{semver}/sign")
async def sign(
    semver: str,
    request: SignRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """W4 — ký một phiếu kích hoạt."""
    staff = require_workflow_permission(authorization, "workflow.activate")
    try:
        return registry.sign(semver, staff["approver_id"], staff["role"], request.note).as_dict()
    except WorkflowRegistryError as error:
        _raise(error)
        raise


@router.post("/{semver}/activate")
async def activate(semver: str, authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """Kích hoạt sau khi đủ chữ ký. Bản `ACTIVE` cũ chuyển `ARCHIVED`."""
    staff = require_workflow_permission(authorization, "workflow.activate")
    try:
        return registry.activate(semver, staff["approver_id"])
    except WorkflowRegistryError as error:
        _raise(error)
        raise


@router.post("/{semver}/rollback")
async def rollback(
    semver: str,
    request: RollbackRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Quay về một bản đã từng `ACTIVE`. Một chữ ký là đủ."""
    staff = require_workflow_permission(authorization, "workflow.activate")
    try:
        return registry.rollback(semver, staff["approver_id"], request.note)
    except WorkflowRegistryError as error:
        _raise(error)
        raise


__all__ = ["router", "get_authenticated_staff_info"]
