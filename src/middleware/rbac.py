"""Middleware / Helper Phân quyền theo vai trò (RBAC) — NV4."""

from fastapi import HTTPException

from src.services.auth_service import StaffAuthService

# Định ánh xạ cấp độ của vai trò
# Thang số này chỉ dành cho **quyền duyệt tiền**: L1 < L2 < L3 < L4.
#
# `workflow_editor` / `workflow_admin` cố ý KHÔNG có mặt ở đây. Quyền sửa quy
# trình không nằm trên cùng một trục với quyền duyệt số tiền lớn — nhét vào là
# mã hóa một quan hệ thứ tự không tồn tại ("sửa rule bằng 3 lần duyệt tiền"),
# và lỗi sinh ra sẽ im lặng: một người soạn luật bỗng nhiên duyệt được hồ sơ
# cấp L3. Xem ADR-006.
ROLE_LEVELS: dict[str, int] = {
    "staff_l1": 1,
    "staff_l2": 2,
    "staff_l3": 3,
    "staff_l4": 4,
    "security_officer": 99,
}

#: Trục quyền riêng cho registry workflow — tập permission, không phải thang số.
WORKFLOW_PERMISSIONS: dict[str, frozenset[str]] = {
    "workflow_admin": frozenset({"workflow.read", "workflow.draft", "workflow.activate"}),
    # Soạn được, nhưng KHÔNG tự kích hoạt được: người soạn tự duyệt thì gate là giả.
    "workflow_editor": frozenset({"workflow.read", "workflow.draft"}),
    "staff_l4": frozenset({"workflow.read", "workflow.activate"}),
    "staff_l3": frozenset({"workflow.read"}),
    "security_officer": frozenset({"workflow.read"}),
}

# Định ánh xạ cấp độ của tier
TIER_LEVELS: dict[str, int] = {
    "L1": 1,
    "L2": 2,
    "L3": 3,
    "L4": 4,
}


def can_approve_tier(role: str, tier: str) -> bool:
    """Kiểm tra role nhân viên có đủ quyền phê duyệt tier hay không.

    Args:
        role: Enum/string vai trò nhân viên (vd: 'staff_l3')
        tier: Enum/string cấp phê duyệt (vd: 'L2')

    Returns:
        bool: True nếu đủ quyền
    """
    role_str = role.value if hasattr(role, "value") else str(role)
    role_str = str(role_str).lower()

    tier_str = tier.value if hasattr(tier, "value") else str(tier)
    tier_str = str(tier_str).upper()

    user_level = ROLE_LEVELS.get(role_str, 0)
    required_level = TIER_LEVELS.get(tier_str, 99)

    return user_level >= required_level


def can_view_queue_tier(role: str, tier: str) -> bool:
    """Kiểm tra role nhân viên có quyền xem hàng chờ tier hay không.

    Cấp cao hơn có thể xem hàng chờ cấp thấp hơn hoặc bằng.
    """
    return can_approve_tier(role, tier)


def verify_approver_role(role: str, tier: str) -> None:
    """Kiểm tra role, nếu không đủ quyền thì bắn HTTPException 403 INSUFFICIENT_ROLE."""
    if not can_approve_tier(role, tier):
        raise HTTPException(
            status_code=403,
            detail="INSUFFICIENT_ROLE",
        )


def resolve_approver_credential(authorization_header: str | None) -> str | None:
    """Rút approver_id đứng sau một credential Authorization.

    Ưu tiên staff session token đã ký do cổng nhân viên phát hành. Giá trị chưa
    ký được coi là approver_id thô — đường cũ mà bộ test nội bộ đang dùng.
    """
    if not authorization_header or not authorization_header.strip():
        return None

    auth_str = authorization_header.strip()
    credential = auth_str[7:].strip() if auth_str.lower().startswith("bearer ") else auth_str
    if not credential:
        return None

    return StaffAuthService.approver_id_from_token(credential) or credential


def verify_token_approver(authorization_header: str | None, payload_approver_id: str) -> str:
    """Xác thực token từ Header và chống mạo danh approver_id.

    - Thiếu token -> 401 UNAUTHORIZED
    - Token không khớp approver_id trong body -> 403 CANNOT_SPOOF_APPROVER
    """
    token_id = resolve_approver_credential(authorization_header)
    if token_id is None:
        raise HTTPException(status_code=401, detail="UNAUTHORIZED")

    if payload_approver_id and token_id != payload_approver_id:
        raise HTTPException(status_code=403, detail="CANNOT_SPOOF_APPROVER")

    return token_id


def get_authenticated_staff_info(authorization_header: str | None) -> tuple[str, str]:
    """Lấy (approver_id, role) từ Authorization header đã ký hoặc raw token nội bộ.

    Trả về:
        tuple[str, str]: (approver_id, role)
    Ném lỗi:
        401 UNAUTHORIZED nếu thiếu token hoặc token không hợp lệ
    """
    if not authorization_header or not authorization_header.strip():
        raise HTTPException(status_code=401, detail="UNAUTHORIZED")

    auth_str = authorization_header.strip()
    credential = auth_str[7:].strip() if auth_str.lower().startswith("bearer ") else auth_str
    if not credential:
        raise HTTPException(status_code=401, detail="UNAUTHORIZED")

    # 1. Thử giải mã JWT đã ký từ StaffAuthService
    try:
        payload = StaffAuthService.decode_session_token(credential)
        approver_id = payload.get("approver_id")
        role = payload.get("role")
        if approver_id and role:
            return str(approver_id), str(role)
    except ValueError:
        pass

    # 2. Thử tra cứu approver_id thô (cho test suites)
    from src.services.approval_service import get_approver

    approver = get_approver(credential)
    if approver:
        return approver.approver_id, approver.role.value

    raise HTTPException(status_code=401, detail="UNAUTHORIZED")


# ==========================================
# WORKFLOW SPECIFIC RBAC CAPABILITIES
# ==========================================


def can_edit_workflow(role: str) -> bool:
    """Kiểm tra quyền soạn luật / sửa luật / sửa tham số (workflow_editor, staff_l3, staff_l4)."""
    role_str = (role.value if hasattr(role, "value") else str(role)).lower()
    return role_str in ("workflow_editor", "staff_l3", "staff_l4")


def can_review_workflow(role: str) -> bool:
    """Kiểm tra quyền chạy dry-run & submit change request (workflow_editor, staff_l3, staff_l4)."""
    role_str = (role.value if hasattr(role, "value") else str(role)).lower()
    return role_str in ("workflow_editor", "staff_l3", "staff_l4")


def can_submit_workflow(role: str) -> bool:
    """Alias cho can_review_workflow."""
    return can_review_workflow(role)


def can_sign_workflow(role: str) -> bool:
    """Kiểm tra quyền ký duyệt change request (workflow_editor, staff_l4).

    Lưu ý: staff_l3 và security_officer KHÔNG được ký!
    """
    role_str = (role.value if hasattr(role, "value") else str(role)).lower()
    return role_str in ("workflow_editor", "staff_l4")


def can_approve_workflow(role: str) -> bool:
    """Alias cho can_sign_workflow."""
    return can_sign_workflow(role)


def can_activate_workflow(role: str) -> bool:
    """Kiểm tra quyền kích hoạt workflow (staff_l4).

    Lưu ý: workflow_editor KHÔNG được activate!
    """
    role_str = (role.value if hasattr(role, "value") else str(role)).lower()
    return role_str == "staff_l4"


def can_rollback_workflow(role: str) -> bool:
    """Kiểm tra quyền rollback break-glass workflow (staff_l4, security_officer).

    Lưu ý: workflow_editor KHÔNG được rollback!
    """
    role_str = (role.value if hasattr(role, "value") else str(role)).lower()
    return role_str in ("staff_l4", "security_officer")


def workflow_permissions(role: str) -> frozenset[str]:
    """Tập permission workflow của một vai trò. Vai lạ thì không có quyền nào."""
    role_str = role.value if hasattr(role, "value") else str(role)
    return WORKFLOW_PERMISSIONS.get(role_str, frozenset())


def require_workflow_permission(authorization_header: str | None, permission: str) -> dict[str, str]:
    """Chặn ở tầng API theo trục quyền workflow, không theo `ROLE_LEVELS`.

    Trả về `{"approver_id", "role"}` để endpoint biết ai đang thao tác — chữ ký
    kích hoạt cần đúng danh tính đó.
    """
    approver_id, role = get_authenticated_staff_info(authorization_header)
    if permission not in workflow_permissions(role):
        raise HTTPException(
            status_code=403,
            detail={"error_code": "INSUFFICIENT_ROLE", "message": f"Vai trò {role} không có quyền {permission}"},
        )
    return {"approver_id": approver_id, "role": role}
