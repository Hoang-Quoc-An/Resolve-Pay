from pydantic import BaseModel, Field


class AuthVerifyRequest(BaseModel):
    """Request đã chốt cho POST /auth/verify."""

    phone_number: str = Field(..., min_length=9, max_length=15, examples=["0901234567"])
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$", examples=["482910"])


class AuthVerifyResponse(BaseModel):
    """Response đã chốt cho POST /auth/verify."""

    authenticated_user_id: str = Field(..., examples=["cus_882"])
    session_token: str = Field(..., examples=["eyJhbGciOi..."])
    expires_at: str = Field(..., examples=["2026-08-08T10:15:00Z"])
    #: Tên khách tự xưng hô trên giao diện. Đây là dữ liệu của chính người vừa
    #: xác thực nên không mở rộng phạm vi lộ dữ liệu; để trống khi không tra được.
    full_name: str | None = Field(default=None, examples=["Hoàng Quốc An"])


class StaffLoginRequest(BaseModel):
    """Request cho POST /auth/staff/login."""

    approver_id: str = Field(..., min_length=2, max_length=32, examples=["nv_103"])
    passcode: str = Field(..., min_length=4, max_length=128, examples=["resolvepay-demo"])


class StaffProfile(BaseModel):
    """Hồ sơ nhân viên phê duyệt đang đăng nhập."""

    approver_id: str = Field(..., examples=["nv_103"])
    full_name: str = Field(..., examples=["Le Van L3"])
    role: str = Field(..., examples=["staff_l3"])
    tier: str = Field(..., examples=["L3"], description="Cấp phê duyệt cao nhất nhân viên được thao tác")
    role_level: int = Field(..., examples=[3])


class StaffSessionResponse(BaseModel):
    """Response cho POST /auth/staff/login."""

    profile: StaffProfile
    session_token: str = Field(..., examples=["eyJhbGciOi..."])
    expires_at: str = Field(..., examples=["2026-08-14T10:15:00Z"])
