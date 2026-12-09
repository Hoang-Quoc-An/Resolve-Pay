from datetime import datetime

from pydantic import BaseModel, Field

from src.agents.state import ComplaintCategory, FraudFlag, ProposalStatus, RiskScore, TicketState
from src.models.conversation import MessageView

# ==========================================
# 1. DATA CONTRACT CHO OBJECT REFUND_PROPOSAL (NV3 -> NV4)
# ==========================================


class RefundProposalCreate(BaseModel):
    """Schema input khi Agent gọi propose_resolution()."""

    ticket_id: str = Field(..., examples=["TCK-000456"], description="Mã ticket khiếu nại")
    amount: float = Field(..., ge=0, examples=[3200000], description="Số tiền đề xuất hoàn")
    option: str = Field(..., examples=["hoan_tien_giao_dich_trung"], description="Loại giải pháp hoàn tiền")
    risk_score: RiskScore = Field(default=RiskScore.LOW, description="Mức rủi ro (low, medium, high)")
    fraud_flag: FraudFlag = Field(default=FraudFlag.NONE, description="Cờ gian lận từ tool kiểm tra")
    clause_code: str | None = Field(default=None, description="Mã căn cứ chính sách của nhánh")
    evidence: list[str] = Field(default_factory=list, description="Danh sách bằng chứng thu thập được")


class RefundProposal(BaseModel):
    """Data Contract chính thức của refund_proposal object (NV3 xuất sang NV4)."""

    proposal_id: str = Field(..., examples=["RP-000123"], description="Mã đề xuất duy nhất")
    ticket_id: str = Field(..., examples=["TCK-000456"], description="Mã ticket khiếu nại gốc")
    amount: float = Field(..., ge=0, examples=[3200000], description="Số tiền đề xuất hoàn")
    option: str = Field(..., examples=["hoan_tien_giao_dich_trung"], description="Loại giải pháp xử lý")
    risk_score: RiskScore = Field(default=RiskScore.LOW, description="Mức rủi ro tính bởi Engine")
    fraud_flag: FraudFlag = Field(default=FraudFlag.NONE, description="Cờ gian lận tính bởi Engine")
    clause_code: str | None = Field(default=None, description="Mã căn cứ chính sách của đề xuất")
    txn_snapshot: dict | None = Field(default=None, description="Snapshot trạng thái giao dịch tại thời điểm tạo")
    recommended_tier: str | None = Field(
        default=None, examples=["L3"], description="Cấp phê duyệt do NV4 định tuyến (L1, L2, L3, L4)"
    )
    sla_deadline: str | None = Field(
        default=None, examples=["2026-08-15T00:00:00Z"], description="Deadline SLA phê duyệt"
    )
    superseded_proposal_id: str | None = Field(
        default=None,
        description="Proposal bị thay thế khi khách gửi khiếu nại lại",
    )
    rejected_at_tier: str | None = Field(
        default=None,
        description="Cấp đã từ chối proposal trước đó",
    )
    status: ProposalStatus = Field(
        default=ProposalStatus.DRAFT, description="Luồng: DRAFT -> AWAITING_APPROVAL -> APPROVED/REJECTED -> EXECUTED"
    )
    param_version_id: str | None = Field(default=None, description="Mã phiên bản tham số L3 áp dụng")
    evidence: list[str] = Field(default_factory=list, description="Danh sách mã bằng chứng đối chiếu")
    created_by: str = Field(default="AI_AGENT", description="Người tạo đề xuất")
    created_at: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat(), description="Thời điểm tạo (ISO8601)"
    )


# ==========================================
# 2. TICKET & API CONTRACT SCHEMAS (NV3 API)
# ==========================================


class TicketCreateRequest(BaseModel):
    """Request từ NV1 kích hoạt Engine điều tra (POST /api/v1/tickets)."""

    ticket_id: str = Field(..., examples=["TCK-000456"], description="Mã ticket vừa tạo ở Form NV1")


class TicketDispatchResponse(BaseModel):
    ticket_id: str
    state: TicketState


class DebugInvestigateRequest(BaseModel):
    tx_id: str = Field(..., min_length=1, examples=["GD-3003"])
    category: ComplaintCategory
    authenticated_user_id: str = Field(..., min_length=1, examples=["cus_882"])
    #: Chạy thử trên một bản workflow cụ thể. Bỏ trống = bản đang `ACTIVE`.
    #: Đây là cách xem một thay đổi rule đổi kết quả thế nào **trước khi** kích
    #: hoạt nó, mà không đụng tới ticket thật nào.
    workflow_version_id: str | None = Field(default=None, examples=["WF-000001"])


class WorkflowVersionSummary(BaseModel):
    """Một bản workflow chọn được ở ô chọn version của màn S10."""

    version_id: str
    semver: str
    status: str
    rule_count: int


class DebugToolCall(BaseModel):
    timestamp: str
    tool_name: str
    output_summary: str


class DebugInvestigationDetails(BaseModel):
    matched_tx_id: str | None = None
    duplicate_amount: int | float | None = None
    time_gap_seconds: int | float | None = None
    source: str | None = None


class DebugInvestigateResponse(BaseModel):
    classification: str | None = None
    evidence: list[str] = Field(default_factory=list)
    clause_code: str | None = None
    state: TicketState
    tool_calls: list[DebugToolCall] = Field(default_factory=list)
    details: DebugInvestigationDetails | None = None
    #: Bản đã chạy và rule đã khớp. Không có hai trường này thì màn chạy thử
    #: chỉ nói được "ra kết quả gì" chứ không nói được "vì dòng nào".
    workflow_version_id: str | None = None
    workflow_semver: str | None = None
    rule_id: str | None = None


class TicketTimelineItem(BaseModel):
    """Một bước trên dòng thời gian gửi cho khách.

    Cố ý không có `summary`: mô tả kỹ thuật của bước nằm trong `activity_log`
    nội bộ, còn câu chữ cho khách do giao diện giữ.
    """

    timestamp: str
    action: str
    tool_name: str | None = None


class TicketResponse(BaseModel):
    """Response thông tin chi tiết & trạng thái Ticket (GET /api/v1/tickets/{ticket_id})."""

    ticket_id: str = Field(..., examples=["TCK-000456"])
    customer_id: str = Field(..., examples=["cus_882"])
    category: ComplaintCategory = Field(...)
    classification: str | None = Field(default=None, examples=["trung_lap_ky_thuat"])
    state: TicketState = Field(..., examples=[TicketState.PENDING_APPROVAL])
    evidence: list[str] = Field(default_factory=list)
    timeline: list[TicketTimelineItem] = Field(default_factory=list)
    sla_deadline: str | None = Field(default=None, examples=["2026-09-06T00:00:00Z"])
    proposal_id: str | None = Field(default=None, examples=["RP-000123"])
    response_message: str | None = Field(default=None, description="Thông báo trả lời cho khách")
    created_at: str = Field(...)
    updated_at: str = Field(...)


# ==========================================
# 4. LEGACY CHAT SCHEMAS (Giữ tương thích)
# ==========================================


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000, description="Tin nhắn từ user")


class ChatResponse(BaseModel):
    response: str = Field(..., description="Phản hồi từ agent")
    analysis: str = Field(default="", description="Phân tích nội bộ")


# ==========================================
# 5. HỢP ĐỒNG AGENT TIẾP NHẬN NHIỀU LƯỢT (R2)
# ==========================================
#
# Hai endpoint dùng chung hình dạng dưới đây:
#
#   POST /conversations/{id}/intake/turn     — một lượt, không bao giờ tạo ticket
#   POST /conversations/{id}/intake/confirm  — xác nhận cuối, tạo đúng một ticket
#
# Giao diện không tự suy ra bước kế tiếp: `next_actions` là danh sách **đóng**
# các thao tác hợp lệ ở lượt này, do backend dựng. UI dựng nút từ đó chứ không
# tự quyết định khi nào được phép gửi — luật gửi nằm ở một chỗ duy nhất.


class IntakeCandidate(BaseModel):
    """Một giao dịch ứng viên. Mọi trường đọc thẳng từ bảng `transaction`.

    Cố ý **không** có `counterparty_id`: đường đọc giao dịch cho khách ở
    `GET /accounts/{id}/recent-transactions` cũng không trả mã khách khác, và
    kênh chat không phải chỗ nới rộng ranh giới đó. `counterparty` chỉ mang mã
    đơn vị nhận tiền (merchant) khi có.
    """

    tx_id: str = Field(..., examples=["GD-4001"])
    amount: float = Field(..., examples=[880000])
    created_at: str = Field(..., examples=["2026-08-04T09:00:00Z"])
    status: str = Field(..., examples=["SUCCESS"])
    counterparty: str | None = Field(default=None, examples=["m_772"])
    reference_code: str | None = Field(default=None, examples=["DH-HOLD-4001"])


class IntakeNextAction(BaseModel):
    """Một thao tác UI hợp lệ ở lượt hiện tại."""

    kind: str = Field(..., examples=["select_transaction"])
    label: str = Field(..., examples=["Chọn giao dịch này"])
    tx_id: str | None = None
    field: str | None = Field(default=None, examples=["merchant_type"])
    value: str | None = Field(default=None, examples=["hoc_phi"])
    #: Chỉ có ở `kind="confirm"`. Gửi lại nguyên vẹn ở lượt xác nhận.
    confirmation_token: str | None = None


class IntakeConfirmation(BaseModel):
    """Bản xác nhận cuối khách phải đọc trước khi ticket ra đời."""

    confirmation_token: str
    category: str
    category_label: str
    reason_code: str
    reason_label: str
    tx_id: str
    amount: float
    created_at: str
    note: str


class IntakeActionRequest(BaseModel):
    """Thao tác khách bấm, thay cho việc gõ text."""

    kind: str = Field(..., examples=["select_transaction"])
    tx_id: str | None = None
    field: str | None = None
    value: str | None = None


class IntakeTurnRequest(BaseModel):
    """Một lượt: khách gõ text, bấm nút, hoặc cả hai."""

    text: str | None = Field(default=None, max_length=5000)
    action: IntakeActionRequest | None = None


class IntakeConfirmRequest(BaseModel):
    """Xác nhận cuối. Token là idempotency key: retry mang cùng token, không tạo ticket thứ hai."""

    confirmation_token: str = Field(..., min_length=1, max_length=64)


class IntakeTurnResponse(BaseModel):
    """Trạng thái đầy đủ của thread sau một lượt.

    `messages` là **toàn bộ** transcript chứ không phải phần thêm mới: giao diện
    dựng lại từ một nguồn duy nhất thì không có đường nào để nó hiển thị lệch với
    bằng chứng trong DB.
    """

    conversation_id: str
    intake_state: str = Field(..., examples=["SELECTING_TRANSACTION"])
    phase: str = Field(..., examples=["OPEN"])
    can_send_message: bool
    #: Câu hỏi/câu chốt của agent ở lượt này — cũng là message cuối trong transcript.
    question: str | None = None
    candidates: list[IntakeCandidate] = Field(default_factory=list)
    next_actions: list[IntakeNextAction] = Field(default_factory=list)
    confirmation: IntakeConfirmation | None = None
    ticket_id: str | None = None
    #: Slot đã bóc tách được, để giao diện hiện lại điều agent đang hiểu.
    slots: dict[str, object] = Field(default_factory=dict)
    messages: list[MessageView] = Field(default_factory=list)
