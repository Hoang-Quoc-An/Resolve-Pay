from __future__ import annotations

from enum import StrEnum
from typing import Any, TypedDict


class TicketState(StrEnum):
    """The states in the approved complaint lifecycle."""

    NEW = "NEW"
    VERIFYING_IDENTITY = "VERIFYING_IDENTITY"
    INVESTIGATING = "INVESTIGATING"
    PENDING_HUMAN_REVIEW = "PENDING_HUMAN_REVIEW"
    NO_ACTION_NEEDED = "NO_ACTION_NEEDED"
    AWAITING_RECIPIENT = "AWAITING_RECIPIENT"
    RECIPIENT_ACCEPTED = "RECIPIENT_ACCEPTED"
    RETURN_PROCESSING = "RETURN_PROCESSING"
    RECIPIENT_REJECTED = "RECIPIENT_REJECTED"
    RECIPIENT_TIMEOUT = "RECIPIENT_TIMEOUT"
    RETURN_FAILED = "RETURN_FAILED"
    RETURN_COMPLETED = "RETURN_COMPLETED"
    RETURN_PARTNER = "RETURN_PARTNER"
    AWAITING_PARTNER = "AWAITING_PARTNER"
    AWAITING_MERCHANT = "AWAITING_MERCHANT"
    PROPOSED = "PROPOSED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    ESCALATED_TIER = "ESCALATED_TIER"
    ESCALATED_SLA = "ESCALATED_SLA"
    ESCALATED_FRAUD = "ESCALATED_FRAUD"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    CLOSED = "CLOSED"


class ComplaintCategory(StrEnum):
    """Các loại tiếp nhận; ``OTHER_PROBLEM`` luôn do chuyên viên xử lý."""

    CHUYEN_NHAM = "chuyen_nham"
    TIEN_CHUA_VE = "tien_chua_ve"
    TRU_TIEN_HAI_LAN = "tru_tien_hai_lan"
    HOAN_TIEN = "hoan_tien"
    OTHER_PROBLEM = "other_problem"


class RiskScore(StrEnum):
    """Risk score produced by ``check_fraud_signal``."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FraudFlag(StrEnum):
    """Fraud flag produced by ``check_fraud_signal``."""

    NONE = "none"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"


class ProposalStatus(StrEnum):
    """Trạng thái đề xuất hoàn tiền / điều chỉnh số dư."""

    DRAFT = "DRAFT"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    AWAITING_SECOND_APPROVAL = "AWAITING_SECOND_APPROVAL"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    REJECTED = "REJECTED"
    INVESTIGATING = "INVESTIGATING"
    EXECUTED = "EXECUTED"
    EXECUTION_FAILED = "EXECUTION_FAILED"


class AgentState(TypedDict, total=False):
    """Shared state carried through the Role 2 investigation graph."""

    # 1. Thông tin cơ bản Ticket đầu vào
    query: str | None
    analysis: str | None
    response: str | None
    ticket_id: str

    customer_id: str
    authenticated_user_id: str
    account_id: str
    tx_id: str | None
    category: str  # 4 luồng tự động hoặc other_problem (chỉ hàng chờ thủ công)
    reason_code: str
    form_data: dict[str, Any]

    # 2. Trạng thái vòng đời ticket
    state: str  # Giá trị thuộc TicketState
    # Bản workflow đóng băng lúc tiếp nhận ticket, không tra lại (ADR-004)
    workflow_version_id: str | None
    sla_deadline: str | None

    # 3. Kết quả thu thập từ Tool điều tra (NV2)
    tx_info: dict[str, Any] | None  # get_transaction_status
    tx_history: list[dict[str, Any]] | None  # get_transaction_history
    duplicate_info: dict[str, Any] | None  # check_duplicate_transaction
    partner_status_info: dict[str, Any] | None  # check_partner_bank_status
    fraud_info: dict[str, Any] | None  # check_fraud_signal

    # 4. Kết quả Phân loại & Đề xuất của Engine (NV3)
    classification: (
        str | None
    )  # Nguyên nhân phân loại (e.g. tranh_chap_dan_su, loi_treo_giao_dich, trung_lap_ky_thuat...)
    hitl_required: bool  # Có bắt buộc duyệt HITL hay không
    clause_code: str | None
    evidence: list[str]
    policy_source: str | None  # Trích dẫn chính sách ghi cứng

    # 5. Data Contract của Đề xuất hoàn tiền (refund_proposal) gửi sang NV4
    proposal: dict[str, Any] | None

    # Vết quyết định của interpreter: {workflow_version_id, rule_id, fact_dict, outcome}
    decision_trace: dict[str, Any] | None

    # 6. Thông tin phản hồi CSKH & Log hệ thống
    response_message: str | None
    error: str | None
    activity_logs: list[dict[str, Any]]
