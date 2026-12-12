"""Truy vấn danh sách khiếu nại cho cổng khách hàng và cổng nhân viên.

Bảng `ticket` trong SQL là nguồn sự thật cho việc liệt kê: nó tồn tại cho mọi
khiếu nại, kể cả những ca không bao giờ sinh đề xuất hoàn tiền. Các màn hình
dựng quanh proposal không nhìn thấy nhóm đó, nên phần liệt kê phải đi từ ticket.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.agents.state import TicketState
from src.models.customer import Customer
from src.models.return_request import ReturnRequest
from src.models.ticket import Ticket

# Ba nhóm trạng thái dùng chung cho cả hai cổng.
#
# `NEEDS_HUMAN` là nhóm màn S8 phụ trách: hệ thống đã dừng và chờ người xử lý
# trực tiếp. Tách riêng khỏi `IN_PROGRESS` để những ca này không lẫn vào danh
# sách đang chạy tự động rồi bị bỏ quên.
IN_PROGRESS_STATES: frozenset[str] = frozenset(
    {
        TicketState.NEW.value,
        TicketState.VERIFYING_IDENTITY.value,
        TicketState.INVESTIGATING.value,
        TicketState.AWAITING_PARTNER.value,
        TicketState.AWAITING_RECIPIENT.value,
        TicketState.RECIPIENT_ACCEPTED.value,
        TicketState.RETURN_PROCESSING.value,
        TicketState.AWAITING_MERCHANT.value,
        TicketState.PROPOSED.value,
        TicketState.PENDING_APPROVAL.value,
        TicketState.ESCALATED_TIER.value,
        TicketState.APPROVED.value,
        TicketState.EXECUTING.value,
    }
)

NEEDS_HUMAN_STATES: frozenset[str] = frozenset(
    {
        TicketState.PENDING_HUMAN_REVIEW.value,
        TicketState.RECIPIENT_TIMEOUT.value,
        TicketState.RETURN_FAILED.value,
        TicketState.RETURN_PARTNER.value,
        TicketState.ESCALATED_SLA.value,
        TicketState.ESCALATED_FRAUD.value,
        TicketState.EXECUTION_FAILED.value,
    }
)

RESOLVED_STATES: frozenset[str] = frozenset(
    {
        TicketState.NO_ACTION_NEEDED.value,
        TicketState.RETURN_COMPLETED.value,
        TicketState.RECIPIENT_REJECTED.value,
        TicketState.EXECUTED.value,
        TicketState.REJECTED.value,
        TicketState.CLOSED.value,
    }
)

GROUPS: dict[str, frozenset[str]] = {
    "dang_xu_ly": IN_PROGRESS_STATES,
    "can_xu_ly_tay": NEEDS_HUMAN_STATES,
    "da_giai_quyet": RESOLVED_STATES,
}

# Chỉ bộ phận an ninh mới đọc được hồ sơ nghi vấn gian lận.
SECURITY_ONLY_STATES: frozenset[str] = frozenset({TicketState.ESCALATED_FRAUD.value})

# Câu chữ hiển thị cho khách hàng, theo bảng đã chốt trong tài liệu user flow.
# Khách không bao giờ nhìn thấy tên trạng thái kỹ thuật hay ngôn ngữ nội bộ, nên
# đây là nguồn duy nhất cho cả trang chi tiết lẫn danh sách khiếu nại.
CUSTOMER_STATE_LABEL: dict[str, str] = {
    "AWAITING_RECIPIENT": "Đã gửi yêu cầu hoàn trả. Ví đang chờ người nhận phản hồi.",
    "RECIPIENT_ACCEPTED": "Người nhận đã đồng ý hoàn trả.",
    "RETURN_PROCESSING": "Ví đang kiểm tra điều kiện hoàn trả.",
    "RECIPIENT_REJECTED": "Người nhận đã từ chối. Hãy lưu biên nhận và mã hồ sơ để liên hệ bộ phận hỗ trợ.",
    "RECIPIENT_TIMEOUT": "Đã hết hạn phản hồi. Chuyên viên sẽ tiếp tục hỗ trợ bạn.",
    "RETURN_FAILED": "Chưa thể hoàn trả. Chuyên viên đang đối chiếu giao dịch.",
    "RETURN_COMPLETED": "Tiền đã được chuyển lại vào ví của bạn.",
    "RETURN_PARTNER": "Đã gửi yêu cầu tra soát đến đối tác. Chuyên viên đang theo dõi phản hồi.",
    "INVESTIGATING": "Hệ thống đang tra cứu giao dịch của quý khách.",
    "AWAITING_PARTNER": (
        "Giao dịch đang được đối soát với ngân hàng đối tác. Thời gian xử lý tối đa theo quy định là 30 ngày làm việc."
    ),
    "AWAITING_MERCHANT": "Yêu cầu đang được đối chiếu với đơn vị bán hàng.",
    "PENDING_HUMAN_REVIEW": "Yêu cầu của quý khách đang chờ chuyên viên xem xét.",
    "PROPOSED": "Hệ thống đang chuẩn bị hồ sơ xử lý cho yêu cầu của quý khách.",
    "PENDING_APPROVAL": "Yêu cầu hoàn tiền đã được ghi nhận và đang chờ bộ phận kiểm soát phê duyệt.",
    "APPROVED": "Yêu cầu đã được duyệt. Hệ thống đang xử lý chuyển tiền.",
    "EXECUTING": "Yêu cầu đã được duyệt. Hệ thống đang xử lý chuyển tiền.",
    "EXECUTED": "Đã hoàn tiền thành công về ví của quý khách.",
    "EXECUTION_FAILED": (
        "Yêu cầu đã được duyệt nhưng đang gặp trục trặc kỹ thuật khi chuyển tiền. Chuyên viên đang xử lý."
    ),
    "REJECTED": "Yêu cầu chưa được chấp thuận. Quý khách có thể đề nghị xem xét lại.",
    "ESCALATED_FRAUD": "Hồ sơ đang được Bộ phận An ninh & Pháp chế thẩm định chuyên sâu.",
    "ESCALATED_SLA": "Yêu cầu đang được chuyên viên xử lý trực tiếp.",
    "CLOSED": "Yêu cầu đã được đóng.",
}


def customer_state_label(state: str) -> str:
    return CUSTOMER_STATE_LABEL.get(state, "Yêu cầu của quý khách đang được xử lý.")


def group_of(state: str) -> str:
    """Nhóm trạng thái để giao diện phân tab mà không cần tự suy luận."""
    for name, states in GROUPS.items():
        if state in states:
            return name
    return "dang_xu_ly"


def _row(ticket: Ticket, customer: Customer | None, proposal: Any = None) -> dict[str, Any]:
    return {
        "ticket_id": ticket.ticket_id,
        "customer_id": ticket.customer_id,
        "customer_name": customer.full_name if customer is not None else None,
        "customer_phone": customer.phone_number if customer is not None else None,
        "tx_id": ticket.tx_id,
        "category": ticket.category,
        "reason_code": ticket.reason_code,
        "classification": ticket.classification,
        "state": ticket.state,
        "state_group": group_of(ticket.state),
        "state_label": customer_state_label(ticket.state),
        "clause_code": ticket.clause_code,
        "appeal_count": ticket.appeal_count,
        "sla_deadline": ticket.sla_deadline.isoformat() if ticket.sla_deadline else None,
        "created_at": ticket.created_at.isoformat(),
        "updated_at": ticket.updated_at.isoformat(),
        "proposal_id": getattr(proposal, "proposal_id", None),
        "amount": getattr(proposal, "amount", None),
        "recommended_tier": getattr(proposal, "recommended_tier", None),
        "proposal_status": getattr(proposal, "status", None),
    }


def _attach_proposal(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gắn đề xuất tương ứng nếu ticket đã sinh ra một cái."""
    from src.services.approval_service import get_proposal_by_ticket

    for row in rows:
        proposal = get_proposal_by_ticket(row["ticket_id"])
        if proposal is not None:
            row["proposal_id"] = proposal.proposal_id
            row["amount"] = proposal.amount
            row["recommended_tier"] = proposal.recommended_tier
            row["proposal_status"] = proposal.status.value
    return rows


def list_customer_tickets(db: Session, customer_id: str) -> list[dict[str, Any]]:
    """Lịch sử khiếu nại của chính khách hàng đang đăng nhập."""
    statement = (
        select(Ticket, Customer)
        .join(Customer, Customer.customer_id == Ticket.customer_id, isouter=True)
        .where(Ticket.customer_id == customer_id)
        .order_by(Ticket.created_at.desc())
    )
    rows = [_row(ticket, customer) for ticket, customer in db.execute(statement).all()]
    return _attach_proposal(rows)


def list_all_tickets(
    db: Session,
    *,
    group: str | None = None,
    search: str | None = None,
    include_fraud: bool = False,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Danh sách khiếu nại toàn hệ thống cho nhân viên."""
    statement = (
        select(Ticket, Customer)
        .join(Customer, Customer.customer_id == Ticket.customer_id, isouter=True)
        .order_by(Ticket.updated_at.desc())
        .limit(limit)
    )

    if group in GROUPS:
        statement = statement.where(Ticket.state.in_(tuple(GROUPS[group])))
    if not include_fraud:
        statement = statement.where(Ticket.state.not_in(tuple(SECURITY_ONLY_STATES)))
    if search:
        pattern = f"%{search.strip().lower()}%"
        statement = statement.where(
            or_(
                func.lower(Ticket.ticket_id).like(pattern),
                func.lower(Ticket.customer_id).like(pattern),
                func.lower(func.coalesce(Ticket.tx_id, "")).like(pattern),
                func.lower(func.coalesce(Customer.full_name, "")).like(pattern),
                func.lower(func.coalesce(Customer.phone_number, "")).like(pattern),
            )
        )

    rows = [_row(ticket, customer) for ticket, customer in db.execute(statement).all()]
    # Operational details are available to staff only.
    by_id = {row["ticket_id"]: row for row in rows if row["category"] == "chuyen_nham"}
    if by_id:
        for req in db.scalars(select(ReturnRequest).where(ReturnRequest.ticket_id.in_(by_id))):
            by_id[req.ticket_id].update(
                amount=req.amount, return_reason=req.reason, partner_reference=req.partner_reference
            )
    return _attach_proposal(rows)


def count_by_group(db: Session, *, include_fraud: bool = False) -> dict[str, int]:
    """Số lượng khiếu nại theo từng nhóm, để giao diện hiển thị trên tab."""
    statement = select(Ticket.state, func.count()).group_by(Ticket.state)
    if not include_fraud:
        statement = statement.where(Ticket.state.not_in(tuple(SECURITY_ONLY_STATES)))

    counts = dict.fromkeys(GROUPS, 0)
    for state, total in db.execute(statement).all():
        counts[group_of(str(state))] += int(total)
    return counts


def list_manual_review_tickets(db: Session, *, include_fraud: bool = False) -> list[dict[str, Any]]:
    """Hàng chờ xem xét thủ công (S8) — mọi ca hệ thống đã dừng và chờ người."""
    return list_all_tickets(db, group="can_xu_ly_tay", include_fraud=include_fraud)
