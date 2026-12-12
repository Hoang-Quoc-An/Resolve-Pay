from fastapi import APIRouter, Header, HTTPException, status

from src.config import get_settings
from src.middleware.rbac import ROLE_LEVELS, resolve_approver_credential
from src.models.auth import (
    AuthVerifyRequest,
    AuthVerifyResponse,
    StaffLoginRequest,
    StaffProfile,
    StaffSessionResponse,
)
from src.models.customer import Customer
from src.services.auth_service import AuthService, StaffAuthService
from src.services.db import SessionLocal

router = APIRouter(prefix="/auth", tags=["Authentication"])
DEMO_OTP = "482910"

# Role → cấp phê duyệt cao nhất mà nhân viên được thao tác.
_ROLE_TIER: dict[str, str] = {
    "staff_l1": "L1",
    "staff_l2": "L2",
    "staff_l3": "L3",
    "staff_l4": "L4",
    "security_officer": "L4",
}

# Backwards-compatible aliases used by existing consumers/tests.  The source of
# truth is AuthService; sessions themselves are signed JWTs and need no cache.
otp_attempts = AuthService.otp_attempts
otp_locked_until = AuthService.otp_locked_until
active_sessions: dict[str, dict[str, str]] = {}


def _error(code: str, http_status: int) -> HTTPException:
    return HTTPException(http_status, detail={"error_code": code, "message": code})


@router.post("/verify", response_model=AuthVerifyResponse)
async def verify_auth(request: AuthVerifyRequest) -> AuthVerifyResponse:
    """Verify the demo OTP and issue a 15-minute signed customer session."""
    if AuthService.is_locked(request.phone_number):
        raise _error("TOO_MANY_ATTEMPTS", status.HTTP_429_TOO_MANY_REQUESTS)
    if request.otp != DEMO_OTP:
        AuthService.record_otp_attempt(request.phone_number)
        raise _error("INVALID_OTP", status.HTTP_401_UNAUTHORIZED)

    # OTP delivery is intentionally mocked in this local demo.  Production OTP
    # lookup is a separate integration; unknown demo numbers do not reveal data.
    customer_id = {"0901234567": "cus_882", "0907654321": "cus_777", "0909999999": "cus_910"}.get(
        request.phone_number
    )
    if not customer_id:
        raise _error("INVALID_CUSTOMER", status.HTTP_401_UNAUTHORIZED)
    AuthService.clear_attempts(request.phone_number)
    token = AuthService.issue_session(customer_id)
    payload = AuthService.decode_session_token(token)
    active_sessions[token] = {"authenticated_user_id": customer_id, "expires_at": payload["expires_at"]}
    return AuthVerifyResponse(
        authenticated_user_id=customer_id,
        session_token=token,
        expires_at=payload["expires_at"],
        full_name=_customer_full_name(customer_id),
    )


def _customer_full_name(customer_id: str) -> str | None:
    """Tên hiển thị của khách vừa xác thực, hoặc None nếu không tra được.

    Nuốt lỗi có chủ đích: thiếu tên thì giao diện lùi về số điện thoại, còn
    chặn đăng nhập chỉ vì không đọc được một dòng hiển thị thì thiệt hơn nhiều.
    """
    try:
        with SessionLocal() as session:
            customer = session.get(Customer, customer_id)
            return customer.full_name if customer else None
    except Exception:  # pragma: no cover - hạ tầng DB hỏng, không phải luồng nghiệp vụ
        return None


def _staff_profile(approver_id: str) -> StaffProfile:
    """Dựng hồ sơ nhân viên từ bảng approver, kèm cấp duyệt tương ứng."""
    from src.services.approval_service import get_approver

    approver = get_approver(approver_id)
    if approver is None:
        raise _error("UNKNOWN_APPROVER", status.HTTP_401_UNAUTHORIZED)
    role = approver.role.value
    return StaffProfile(
        approver_id=approver.approver_id,
        full_name=approver.full_name,
        role=role,
        tier=_ROLE_TIER.get(role, "L1"),
        role_level=ROLE_LEVELS.get(role, 0),
    )


@router.post("/staff/login", response_model=StaffSessionResponse)
async def staff_login(request: StaffLoginRequest) -> StaffSessionResponse:
    """Đăng nhập cổng nhân viên và phát hành staff session token đã ký."""
    if request.passcode != get_settings().staff_portal_passcode:
        raise _error("INVALID_STAFF_CREDENTIALS", status.HTTP_401_UNAUTHORIZED)

    profile = _staff_profile(request.approver_id.strip())
    token, expires_at = StaffAuthService.issue_session(profile.approver_id, profile.role)
    return StaffSessionResponse(profile=profile, session_token=token, expires_at=expires_at)


@router.get("/staff/me", response_model=StaffProfile)
async def staff_me(authorization: str | None = Header(None)) -> StaffProfile:
    """Trả hồ sơ nhân viên gắn với staff session token hiện tại."""
    approver_id = resolve_approver_credential(authorization)
    if approver_id is None:
        raise _error("UNAUTHORIZED", status.HTTP_401_UNAUTHORIZED)
    return _staff_profile(approver_id)
