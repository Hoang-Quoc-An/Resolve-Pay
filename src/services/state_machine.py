from __future__ import annotations

import json
import logging
import os
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.agents.state import AgentState, TicketState

logger = logging.getLogger(__name__)


def _parse_optional_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _sync_persistent_ticket(ticket_id: str, data: dict[str, Any]) -> None:
    """Keep Role 1's authoritative SQL ticket aligned with workflow state."""
    from sqlalchemy.exc import SQLAlchemyError

    from src.models.ticket import Ticket
    from src.services.db import SessionLocal

    try:
        with SessionLocal.begin() as db:
            ticket = db.get(Ticket, ticket_id)
            if ticket is None:
                return
            # `category` và `reason_code` đổi được khi chuyên viên phân loại lại
            # một ca xem xét thủ công; không đồng bộ thì danh sách phía nhân viên
            # vẫn hiển thị phân loại cũ.
            for field in (
                "category",
                "reason_code",
                "classification",
                "state",
                "clause_code",
                "evidence",
                "appeal_count",
                "workflow_version_id",
            ):
                if field in data:
                    setattr(ticket, field, data[field])
            if "sla_deadline" in data:
                ticket.sla_deadline = _parse_optional_datetime(data["sla_deadline"])
            ticket.updated_at = datetime.now(UTC)
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        logger.warning("Không thể đồng bộ ticket %s vào SQL store: %s", ticket_id, exc)


def _notify_conversation(ticket_id: str, data: dict[str, Any]) -> None:
    """Seam S-12 — mọi lần ticket đổi trạng thái đều đi qua đây.

    Cắm ở `save_ticket` chứ không cắm ở từng chỗ gọi `transition_state`: engine,
    luồng phê duyệt và màn xem xét thủ công đều đổi state theo đường riêng, nhưng
    cả ba đều phải lưu lại qua repository này. Một chỗ cắm thì không có nhánh nào
    quên báo cho khách.

    Hook **không so trạng thái cũ với trạng thái mới**. Nhiều chỗ gọi sửa tại chỗ
    chính dict đang nằm trong store, nên "trạng thái cũ" đọc ra đã là trạng thái
    mới rồi — một phép so như vậy sẽ im lặng bỏ sót thông báo. Tính idempotent
    nằm ở ràng buộc `(conversation_id, ticket_state)` của bảng `message`, đúng
    yêu cầu "engine chạy lại không đẻ message trùng".
    """
    from src.services.conversation_service import notify_ticket_state_change

    try:
        notify_ticket_state_change(ticket_id, data)
    except Exception as exc:  # pragma: no cover - hàng rào cuối, không được làm hỏng nghiệp vụ
        logger.error("Hook đẩy thông báo hội thoại lỗi ở ticket %s: %s", ticket_id, exc)


# Ma trận chuyển trạng thái hợp lệ (State Machine Matrix)
# Dựa theo sơ đồ stateDiagram-v2 trong docs/02-nghiep-vu/01-tiep-nhan-va-xu-ly-khieu-nai.md
VALID_TRANSITIONS: dict[TicketState, list[TicketState]] = {
    TicketState.NEW: [TicketState.VERIFYING_IDENTITY],
    TicketState.VERIFYING_IDENTITY: [
        TicketState.INVESTIGATING,
        TicketState.PENDING_HUMAN_REVIEW,
        TicketState.CLOSED,
    ],
    TicketState.PENDING_HUMAN_REVIEW: [
        TicketState.INVESTIGATING,
        TicketState.NO_ACTION_NEEDED,
        TicketState.ESCALATED_FRAUD,
    ],
    TicketState.INVESTIGATING: [
        TicketState.PENDING_HUMAN_REVIEW,
        TicketState.NO_ACTION_NEEDED,
        TicketState.AWAITING_RECIPIENT,
        TicketState.AWAITING_PARTNER,
        TicketState.AWAITING_MERCHANT,
        TicketState.PROPOSED,
        TicketState.ESCALATED_FRAUD,
    ],
    TicketState.AWAITING_RECIPIENT: [
        TicketState.RECIPIENT_ACCEPTED,
        TicketState.RECIPIENT_REJECTED,
        TicketState.RECIPIENT_TIMEOUT,
        TicketState.RETURN_FAILED,
        TicketState.RETURN_PARTNER,
        TicketState.ESCALATED_FRAUD,
    ],
    TicketState.RECIPIENT_ACCEPTED: [TicketState.RETURN_PROCESSING],
    TicketState.RETURN_PROCESSING: [
        TicketState.RETURN_COMPLETED,
        TicketState.RETURN_FAILED,
        TicketState.ESCALATED_FRAUD,
    ],
    TicketState.RECIPIENT_REJECTED: [TicketState.CLOSED],
    TicketState.RECIPIENT_TIMEOUT: [TicketState.CLOSED],
    TicketState.RETURN_FAILED: [TicketState.CLOSED],
    TicketState.RETURN_PARTNER: [TicketState.CLOSED],
    TicketState.RETURN_COMPLETED: [TicketState.CLOSED],
    TicketState.AWAITING_PARTNER: [
        TicketState.INVESTIGATING,
        TicketState.ESCALATED_SLA,
    ],
    TicketState.AWAITING_MERCHANT: [
        TicketState.PROPOSED,
        TicketState.NO_ACTION_NEEDED,
        TicketState.ESCALATED_SLA,
    ],
    TicketState.NO_ACTION_NEEDED: [
        TicketState.CLOSED,
    ],
    TicketState.PROPOSED: [
        TicketState.PENDING_APPROVAL,
    ],
    TicketState.PENDING_APPROVAL: [
        TicketState.APPROVED,
        TicketState.REJECTED,
        TicketState.INVESTIGATING,
        TicketState.PENDING_APPROVAL,
        TicketState.ESCALATED_TIER,
    ],
    TicketState.ESCALATED_TIER: [
        TicketState.PENDING_APPROVAL,
    ],
    TicketState.ESCALATED_SLA: [
        TicketState.INVESTIGATING,
        TicketState.PROPOSED,
    ],
    TicketState.ESCALATED_FRAUD: [
        TicketState.CLOSED,
    ],
    TicketState.APPROVED: [
        TicketState.EXECUTING,
    ],
    TicketState.EXECUTING: [
        TicketState.EXECUTED,
        TicketState.PENDING_APPROVAL,
        TicketState.EXECUTION_FAILED,
    ],
    TicketState.EXECUTION_FAILED: [
        TicketState.EXECUTING,
        TicketState.CLOSED,
    ],
    TicketState.REJECTED: [
        TicketState.PENDING_APPROVAL,  # khi khach appeal
        TicketState.CLOSED,
    ],
    TicketState.EXECUTED: [
        TicketState.CLOSED,
    ],
    TicketState.CLOSED: [],  # Trạng thái kết thúc
}


def is_valid_transition(current_state: str, new_state: str) -> bool:
    """Kiểm tra tính hợp lệ của việc chuyển đổi trạng thái ticket."""
    try:
        curr_enum = TicketState(current_state)
        new_enum = TicketState(new_state)
    except ValueError:
        return False

    allowed_next_states = VALID_TRANSITIONS.get(curr_enum, [])
    return new_enum in allowed_next_states


def transition_state(
    state: AgentState | dict[str, Any],
    new_state: TicketState | str,
    actor: str = "AI_AGENT",
    reason: str = "",
) -> dict[str, Any]:
    """Thực hiện chuyển đổi trạng thái ticket và ghi log activity.

    Trả về dictionary chứa 'state' mới và log ghi nhận.
    """
    current_state_str = state.get("state", TicketState.NEW.value)
    new_state_str = new_state.value if isinstance(new_state, TicketState) else new_state

    if not is_valid_transition(current_state_str, new_state_str):
        raise ValueError(f"Chuyển trạng thái KHÔNG HỢP LỆ: từ '{current_state_str}' sang '{new_state_str}'")

    log_entry = {
        "timestamp": datetime.now(UTC).isoformat(),
        "actor": actor,
        "from_state": current_state_str,
        "to_state": new_state_str,
        "reason": reason,
    }

    logs = list(state.get("activity_logs", []))
    logs.append(log_entry)

    return {
        "state": new_state_str,
        "activity_logs": logs,
    }


def _hydrate_ticket_from_sql(ticket_id: str) -> dict[str, Any] | None:
    """Dựng lại ticket workflow từ bảng SQL sau khi tiến trình khởi động lại.

    Bản ghi SQL do Role 1 sở hữu là nguồn sự thật; store trong bộ nhớ chỉ là bộ
    nhớ đệm làm việc. Không có bước này, mọi ticket đã tạo sẽ biến mất khỏi API
    sau mỗi lần restart trong khi khách vẫn bị chặn tạo lại vì trùng ticket.
    """
    from sqlalchemy.exc import SQLAlchemyError

    from src.models.ticket import Ticket
    from src.services.db import SessionLocal

    try:
        with SessionLocal() as db:
            record = db.get(Ticket, ticket_id)
            if record is None:
                return None

            form_data = dict(record.form_data or {})

            # Ticket chỉ tồn tại khi khách đã qua OTP ở bước tiếp nhận, nên danh
            # tính coi như đã xác thực. Bản ghi cũ có thể thiếu hai trường này;
            # thiếu chúng thì engine sẽ hiểu nhầm là xác thực thất bại.
            form_data.setdefault("otp_verified", True)
            if not form_data.get("account_id"):
                from src.services.transaction_repository import TransactionRepository

                account = TransactionRepository(db).get_account_by_customer_id(record.customer_id)
                form_data["account_id"] = account.account_id if account is not None else None

            return {
                "ticket_id": record.ticket_id,
                "customer_id": record.customer_id,
                "authenticated_user_id": record.customer_id,
                "account_id": form_data.get("account_id"),
                "tx_id": record.tx_id,
                "category": record.category,
                "reason_code": record.reason_code,
                "form_data": form_data,
                "note": form_data.get("note"),
                "classification": record.classification,
                "state": record.state,
                "clause_code": record.clause_code,
                "evidence": record.evidence or [],
                "workflow_version_id": record.workflow_version_id,
                "sla_deadline": (
                    record.sla_deadline.replace(tzinfo=record.sla_deadline.tzinfo or UTC).isoformat()
                    if record.sla_deadline
                    else None
                ),
                "appeal_count": record.appeal_count,
                "activity_logs": [],
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
            }
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        logger.warning("Không khôi phục được ticket %s từ SQL store: %s", ticket_id, exc)
        return None


class TicketRepository:
    """Repository ticket workflow: đệm trong bộ nhớ, khôi phục lại từ SQL store."""

    def __init__(self, seed_file: Path | None = None) -> None:
        self._store: dict[str, dict[str, Any]] = {}
        self._seed_file = seed_file or Path(__file__).resolve().parents[2] / "data" / "seed_tickets.json"
        self._seed_tickets = self._load_seed_tickets()

    def _load_seed_tickets(self) -> dict[str, dict[str, Any]]:
        if os.getenv("ENABLE_DEMO_FIXTURES", "false").lower() != "true":
            return {}
        if not self._seed_file.exists():
            return {}
        with self._seed_file.open(encoding="utf-8") as seed_file:
            payload = json.load(seed_file)
        tickets = payload.get("tickets", [])
        return {str(ticket["ticket_id"]): ticket for ticket in tickets}

    def save_ticket(self, ticket_id: str, data: dict[str, Any]) -> dict[str, Any]:
        data["updated_at"] = datetime.now(UTC).isoformat()
        if ticket_id not in self._store:
            data["created_at"] = data.get("created_at", datetime.now(UTC).isoformat())
        self._store[ticket_id] = data
        _sync_persistent_ticket(ticket_id, data)
        _notify_conversation(ticket_id, data)
        return data

    def refresh_return(self, ticket_id: str) -> dict[str, Any]:
        ticket = _hydrate_ticket_from_sql(ticket_id)
        if ticket is None:
            raise ValueError("Không tìm thấy hồ sơ hoàn trả")
        self._store[ticket_id] = ticket
        _notify_conversation(ticket_id, ticket)
        return ticket

    def get_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        ticket = self._store.get(ticket_id)
        if ticket is not None:
            if ticket.get("state") in {"AWAITING_RECIPIENT", "RECIPIENT_TIMEOUT", "RETURN_FAILED", "RETURN_PARTNER"}:
                return _hydrate_ticket_from_sql(ticket_id) or ticket
            return ticket

        seeded = self._seed_tickets.get(ticket_id)
        if seeded is not None:
            return self.save_ticket(ticket_id, deepcopy(seeded))

        hydrated = _hydrate_ticket_from_sql(ticket_id)
        if hydrated is None:
            return None
        self._store[ticket_id] = hydrated
        return hydrated

    def clear(self) -> None:
        self._store.clear()


# Global instance dùng chung cho MVP memory store
ticket_repo = TicketRepository()
