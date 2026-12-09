"""Model Pydantic cho quy trình phê duyệt & phân quyền (NV4)."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from src.agents.state import ProposalStatus, RiskScore


class ApproverRole(StrEnum):
    """Danh sách vai trò nhân viên phê duyệt."""

    STAFF_L1 = "staff_l1"
    STAFF_L2 = "staff_l2"
    STAFF_L3 = "staff_l3"
    WORKFLOW_EDITOR = "workflow_editor"
    #: Quản trị quy trình — soạn và ký kích hoạt được. Nằm trên trục quyền
    #: workflow riêng, không nằm trong `ROLE_LEVELS` của quyền duyệt tiền (ADR-006).
    WORKFLOW_ADMIN = "workflow_admin"
    STAFF_L4 = "staff_l4"
    SECURITY_OFFICER = "security_officer"


class ApprovalTier(StrEnum):
    """Cấp phê duyệt."""

    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


class ApprovalDecision(StrEnum):
    """Quyết định phê duyệt."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MODIFY_AMOUNT = "MODIFY_AMOUNT"
    REQUEST_MORE_INFO = "REQUEST_MORE_INFO"


class Approver(BaseModel):
    """Bảng approver — Mã nhân viên & vai trò."""

    approver_id: str = Field(..., examples=["nv_1024"], description="Mã nhân viên")
    full_name: str = Field(..., examples=["Nguyen Van A"], description="Họ và tên")
    role: ApproverRole = Field(..., description="Vai trò / cấp quyền của nhân viên")


class ApprovalChain(BaseModel):
    """Bảng approval_chain — Nhật ký lịch sử phê duyệt."""

    approval_id: str = Field(..., examples=["AP-000789"], description="Mã định danh lượt phê duyệt")
    proposal_id: str = Field(..., examples=["RP-000123"], description="Mã đề xuất được duyệt")
    tier: ApprovalTier = Field(..., description="Cấp thực hiện phê duyệt")
    approver_id: str = Field(..., description="Mã nhân viên người duyệt")
    decision: ApprovalDecision = Field(..., description="Quyết định phê duyệt")
    note: str | None = Field(default=None, description="Lý do/ghi chú phê duyệt")
    amount_before: float | None = Field(default=None, description="Số tiền trước khi sửa (khi MODIFY_AMOUNT)")
    amount_after: float | None = Field(default=None, description="Số tiền sau khi sửa (khi MODIFY_AMOUNT)")
    decided_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(), description="Thời điểm quyết định (ISO8601)"
    )


class ApproveProposalRequest(BaseModel):
    """Payload request cho POST /proposals/{proposal_id}/approve."""

    approver_id: str = Field(..., examples=["nv_1024"], description="Mã nhân viên người duyệt")
    note: str | None = Field(default=None, description="Ghi chú (bắt buộc với Cấp 3/4)")


class RejectProposalRequest(BaseModel):
    """Payload request cho POST /proposals/{proposal_id}/reject."""

    approver_id: str = Field(..., examples=["nv_1024"], description="Mã nhân viên từ chối")
    reason: str = Field(..., examples=["Không đủ bằng chứng"], description="Lý do từ chối")


class ModifyAmountRequest(BaseModel):
    """Payload request cho POST /proposals/{proposal_id}/modify-amount."""

    approver_id: str = Field(..., examples=["nv_1024"], description="Mã nhân viên sửa số tiền")
    new_amount: float = Field(..., gt=0, examples=[2500000], description="Số tiền điều chỉnh mới")
    note: str = Field(..., examples=["Điều chỉnh theo thực tế hư hỏng"], description="Lý do điều chỉnh số tiền")


class RequestMoreInfoRequest(BaseModel):
    """Payload request cho POST /proposals/{proposal_id}/request-info."""

    approver_id: str = Field(..., examples=["nv_1024"], description="Mã nhân viên yêu cầu thông tin")
    reason: str = Field(..., examples=["Cần bổ sung hóa đơn đối chiếu"], description="Yêu cầu cụ thể")


class ExecuteProposalRequest(BaseModel):
    """Payload request cho POST /internal/proposals/{proposal_id}/execute."""

    idempotency_key: str = Field(..., examples=["KEY-EXEC-00123"], description="Khóa đảm bảo tính lặp lại")


class ExecuteProposalResponse(BaseModel):
    """Response cho POST /internal/proposals/{proposal_id}/execute."""

    proposal_id: str = Field(..., examples=["RP-000123"])
    ticket_id: str = Field(..., examples=["TCK-000456"])
    status: ProposalStatus = Field(...)
    refund_transaction_id: str | None = Field(default=None, examples=["TXN-REFUND-999"])
    executed_at: str | None = Field(default=None)
    message: str = Field(..., examples=["Hoàn tiền thành công"])


class ProposalApprovalResponse(BaseModel):
    """Response cho các thao tác trên POST /proposals/{proposal_id}."""

    proposal_id: str = Field(..., examples=["RP-000123"])
    status: ProposalStatus = Field(...)
    approval_id: str | None = Field(default=None, examples=["AP-000789"])


class ProposalQueueItem(BaseModel):
    """Thông tin đề xuất trong hàng chờ phê duyệt."""

    proposal_id: str = Field(..., examples=["RP-000123"])
    ticket_id: str = Field(..., examples=["TCK-000456"])
    amount: float = Field(..., examples=[3200000])
    risk_score: RiskScore = Field(...)
    recommended_tier: str = Field(..., examples=["L3"])
    status: ProposalStatus = Field(...)
    can_approve: bool = Field(default=True, description="Cờ xác định vai trò hiện tại có đủ quyền duyệt không")
    sla_deadline: str | None = Field(default=None, examples=["2026-09-06T00:00:00Z"])
    created_at: str = Field(...)
    customer_id: str | None = Field(default=None, examples=["cus_882"], description="Chủ ticket")
    category: str | None = Field(default=None, examples=["tru_tien_hai_lan"], description="Loại khiếu nại")
    classification: str | None = Field(default=None, examples=["trung_lap_ky_thuat"], description="Kết luận điều tra")
    ticket_state: str | None = Field(default=None, examples=["PENDING_APPROVAL"])
    option: str | None = Field(default=None, examples=["hoan_tien_giao_dich_trung"])
    fraud_flag: str | None = Field(default=None, examples=["none"])


class ApprovalQueueResponse(BaseModel):
    """Response cho GET /approval-queue."""

    proposals: list[ProposalQueueItem] = Field(default_factory=list)
