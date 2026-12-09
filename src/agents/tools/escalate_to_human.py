"""Tool: escalate_to_human — Route a complaint to the correct human queue."""

from typing import Literal

from langchain_core.tools import tool

from src.agents.state import TicketState

EscalationReason = Literal[
    "fraud_review",
    "fraud_confirmed",
    "sla_doi_soat",
    "doi_chieu_lai",
    "khong_phan_loai_duoc",
]

ESCALATION_STATES = {
    "fraud_review": TicketState.ESCALATED_FRAUD.value,
    "fraud_confirmed": TicketState.ESCALATED_FRAUD.value,
    "sla_doi_soat": TicketState.ESCALATED_SLA.value,
    "doi_chieu_lai": TicketState.PENDING_HUMAN_REVIEW.value,
    "khong_phan_loai_duoc": TicketState.PENDING_HUMAN_REVIEW.value,
}


@tool
def escalate_to_human(ticket_id: str, reason: EscalationReason) -> dict[str, str]:
    """Chuyển ticket sang đúng hàng chờ nhân viên theo lý do đã kiểm soát.

    Tool không tự ghi `activity_log`: `_run_tool` trong `decision_nodes` là chốt
    ghi nhật ký chung cho cả năm tool, và nó ghi đúng `tool.escalate_to_human`.
    Ghi thêm ở đây thì mỗi lần leo thang sinh hai bản ghi trùng nhau, kéo theo
    trang theo dõi của khách in hai lần "Chuyển chuyên viên phụ trách".
    """
    return {"ticket_id": ticket_id, "state": ESCALATION_STATES[reason]}
