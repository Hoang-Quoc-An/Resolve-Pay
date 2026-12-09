"""Schema form tiếp nhận, đọc từ bản workflow đang `ACTIVE`.

Rule mở mà form cứng thì mở khóa đúng nửa luồng: quản lý thêm được nhánh mới
nhưng khách không có cách nào chọn vào nhánh đó. Vì vậy danh mục category,
reason_code và field bắt buộc theo category đều lấy từ registry.

Có đường lùi về hằng số của v1: registry hỏng thì tiếp nhận khiếu nại vẫn phải
chạy. Mất một nhánh mới còn hơn mất cả cổng tiếp nhận.
"""

from __future__ import annotations

from typing import Any

from src.agents.interpreter import WorkflowDefinitionError, get_active_workflow
from src.models.complaints import REASON_CODES_BY_CATEGORY


def _schema() -> dict[str, Any]:
    try:
        return get_active_workflow().intake_schema or {}
    except WorkflowDefinitionError:
        return {}


def _category_entry(category: str) -> dict[str, Any] | None:
    for entry in _schema().get("categories", []):
        if entry.get("value") == category:
            return entry
    return None


def allowed_reason_codes(category: str) -> set[str]:
    """Reason code hợp lệ của một category."""
    entry = _category_entry(category)
    if entry:
        return {str(item["value"]) for item in entry.get("reason_codes", []) if item.get("value")}
    fallback = next(
        (codes for key, codes in REASON_CODES_BY_CATEGORY.items() if str(key) == category),
        set(),
    )
    return {str(code) for code in fallback}


def required_fields(category: str) -> list[str]:
    """Field bắt buộc theo category — tầng API chặn 400 trước khi tới engine."""
    entry = _category_entry(category)
    if entry is not None:
        return [str(field) for field in entry.get("required_fields", [])]
    if category == "hoan_tien":
        return ["merchant_type", "service_delivered"]
    # Vấn đề chưa có luồng tự động phải có lời khai để chuyên viên phân loại.
    return ["note"] if category == "other_problem" else []


def public_schema() -> dict[str, Any]:
    """Schema cho form của khách, kèm mã bản đang chạy để truy vết."""
    try:
        workflow = get_active_workflow()
    except WorkflowDefinitionError:
        return {"categories": [], "merchant_types": []}
    return {
        "workflow_version_id": workflow.version_id,
        "semver": workflow.semver,
        "categories": workflow.intake_schema.get("categories", []),
        "merchant_types": workflow.intake_schema.get("merchant_types", []),
    }
