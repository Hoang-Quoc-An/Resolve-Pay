"""Xương sống kênh hội thoại: vòng đời 3 pha và hook đẩy thông báo (seam S-12).

Đặc tả: `docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md` · ADR-008.

Đây là nơi guardrail **G13** sống. Bất biến I13 — *agent không phát ngôn về kết
quả chưa có* — được bảo đảm bằng **cấu trúc**: thread khóa thì khách không gõ
được, khách không gõ được thì agent không bị hỏi. Chặn ở tầng service chứ không
chỉ ở giao diện; khóa ở giao diện thôi thì nó là trang trí.

Sửa tệp này cần **2 người khác** review (`22-prd-v3-scope.md` §4).
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.agents.state import TicketState
from src.middleware.pdpa_filter import guard_owner
from src.models.conversation import Conversation, ConversationPhase, ConversationType, Message, MessageRole
from src.services.db import SessionLocal
from src.services.logging_service import log_activity

logger = logging.getLogger(__name__)

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "data" / "seed_conversations.json"


# ---------------------------------------------------------------- luật chuyển pha

#: `target_state` khiến thread rời `OPEN` sang `LOCKED` — `27-kenh-hoi-thoai.md` §2.1.
#:
#: Bám vào `target_state`, **không** bám vào `rule_id`: rule đổi được qua giao diện
#: từ v2, nên đọc `rule_id` nghĩa là mỗi lần sửa workflow lại phải sửa kênh hội thoại.
LOCKING_STATES: frozenset[str] = frozenset(
    {
        TicketState.PROPOSED.value,
        TicketState.PENDING_APPROVAL.value,
        TicketState.AWAITING_PARTNER.value,
        TicketState.AWAITING_RECIPIENT.value,
        TicketState.RECIPIENT_TIMEOUT.value,
        TicketState.RETURN_FAILED.value,
        TicketState.RETURN_PARTNER.value,
        TicketState.AWAITING_MERCHANT.value,
        TicketState.PENDING_HUMAN_REVIEW.value,
        TicketState.ESCALATED_FRAUD.value,
    }
)

#: Các trạng thái đóng thread — `27-kenh-hoi-thoai.md` §2.2.
#:
#: Đây là `SETTLED_STATES` của `frontend/app/features/tracking/TicketProgress.tsx`
#: **trừ `EXECUTION_FAILED`**. Xem `EXECUTION_FAILED_KEEPS_LOCKED` ngay dưới.
CLOSING_STATES: frozenset[str] = frozenset(
    {
        TicketState.NO_ACTION_NEEDED.value,
        TicketState.RETURN_COMPLETED.value,
        TicketState.RECIPIENT_REJECTED.value,
        TicketState.EXECUTED.value,
        TicketState.REJECTED.value,
        TicketState.CLOSED.value,
    }
)

#: NGOẠI LỆ DUY NHẤT — `EXECUTION_FAILED` nằm trong `SETTLED_STATES` nhưng **không
#: đóng thread**.
#:
#: Nó không phải kết quả nghiệp vụ mà là lỗi hệ thống lúc ghi sổ. Đóng thread ở đây
#: đồng nghĩa nói với khách "yêu cầu đã xử lý xong" trong khi tiền chưa đi đâu cả.
#: Thread giữ `LOCKED` chờ nhân viên can thiệp, và cũng **không đẩy message** —
#: `generate_cskh_response_node` không có câu nào cho trạng thái này, nên câu duy
#: nhất đẩy được là câu mặc định "đã được xử lý theo quy định hiện hành", tức là
#: nói sai.
#:
#: Ghi chú này tồn tại để lần refactor sau không "sửa cho nhất quán với
#: SETTLED_STATES". Fixture `CNV-010` giữ ca này sống trong bộ test.
EXECUTION_FAILED_KEEPS_LOCKED: str = TicketState.EXECUTION_FAILED.value

#: `PROPOSED` khóa thread nhưng **chưa** đẩy message: câu chữ cho nhánh chờ duyệt
#: cần `proposal` và chỉ có ở `PENDING_APPROVAL` (nhánh 3 của `response_node`).
#: Khóa sớm không bao giờ vi phạm I13; đẩy nhầm câu thì có.
SILENT_LOCKING_STATES: frozenset[str] = frozenset({TicketState.PROPOSED.value})

#: Mọi trạng thái mà hook S-12 phải xử lý. Trạng thái ngoài tập này không đụng
#: tới thread — `INVESTIGATING`, `APPROVED`, `EXECUTING`… là bước trung gian,
#: khách vẫn đang chờ đúng thứ họ được báo lần trước.
NOTIFIABLE_STATES: frozenset[str] = LOCKING_STATES | CLOSING_STATES | {EXECUTION_FAILED_KEEPS_LOCKED}


class ConversationError(Exception):
    """Lỗi nghiệp vụ của kênh hội thoại, kèm mã lỗi để tầng API ánh xạ ra HTTP."""

    error_code = "CONVERSATION_ERROR"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if error_code:
            self.error_code = error_code


class ConversationNotFoundError(ConversationError):
    error_code = "CONVERSATION_NOT_FOUND"


class ConversationLockedError(ConversationError):
    """Thread đang chờ một bên khác — khách không gõ được. Đây là bất biến I13."""

    error_code = "CONVERSATION_LOCKED"


class ConversationEndedError(ConversationError):
    """`ENDED` là vĩnh viễn (I15). Khiếu nại lại đi bằng thread **mới**."""

    error_code = "CONVERSATION_ENDED"


class ConversationOwnerError(ConversationError):
    error_code = "NOT_OWNER"


class TicketAlreadyLinkedError(ConversationError):
    """Mỗi ticket đúng một thread — `27-kenh-hoi-thoai.md` §5."""

    error_code = "TICKET_ALREADY_LINKED"


class InvalidConversationTypeError(ConversationError):
    """Thao tác không hợp lệ đối với loại hội thoại này."""

    error_code = "INVALID_CONVERSATION_TYPE"


def phase_for_ticket_state(ticket_state: str | None) -> ConversationPhase | None:
    """Pha kế tiếp của thread khi ticket chạm `ticket_state`.

    Trả `None` khi trạng thái không đụng tới thread. `EXECUTION_FAILED` trả
    `LOCKED` — xem `EXECUTION_FAILED_KEEPS_LOCKED`.
    """
    if not ticket_state:
        return None
    if ticket_state in CLOSING_STATES:
        return ConversationPhase.ENDED
    if ticket_state in LOCKING_STATES or ticket_state == EXECUTION_FAILED_KEEPS_LOCKED:
        return ConversationPhase.LOCKED
    return None


# ---------------------------------------------------------------- đọc


def get_conversation(session: Session, conversation_id: str) -> Conversation | None:
    return session.get(Conversation, conversation_id)


def get_conversation_by_ticket(session: Session, ticket_id: str) -> Conversation | None:
    return session.scalar(select(Conversation).where(Conversation.ticket_id == ticket_id))


def get_latest_conversation(
    session: Session,
    customer_id: str,
    conversation_type: ConversationType | str | None = None,
) -> Conversation | None:
    """Tìm đoạn hội thoại gần nhất của đúng khách hàng đó.

    Nếu có `conversation_type`, lọc đúng loại đó (complaint_intake hoặc policy_qa).
    Tuyệt đối không trả hội thoại của khách khác.
    """
    stmt = select(Conversation).where(Conversation.customer_id == customer_id)
    if conversation_type is not None:
        c_type = ConversationType(conversation_type)
        stmt = stmt.where(Conversation.conversation_type == c_type)
    stmt = stmt.order_by(Conversation.created_at.desc())
    return session.scalars(stmt).first()


def list_conversations(
    session: Session,
    customer_id: str,
    conversation_type: ConversationType | str | None = None,
    limit: int = 50,
) -> list[Conversation]:
    """Liệt kê danh sách hội thoại của khách hàng theo thứ tự mới nhất."""
    stmt = select(Conversation).where(Conversation.customer_id == customer_id)
    if conversation_type is not None:
        c_type = ConversationType(conversation_type)
        stmt = stmt.where(Conversation.conversation_type == c_type)
    stmt = stmt.order_by(Conversation.created_at.desc()).limit(limit)
    return list(session.scalars(stmt).all())


def list_messages(session: Session, conversation_id: str) -> list[Message]:
    """Transcript đầy đủ, đúng thứ tự ghi. Không cắt bớt — R3 đọc nó làm bằng chứng."""
    return list(
        session.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq)).all()
    )


def require_conversation(session: Session, conversation_id: str) -> Conversation:
    conversation = get_conversation(session, conversation_id)
    if conversation is None:
        raise ConversationNotFoundError(f"Không tìm thấy đoạn hội thoại {conversation_id}")
    return conversation


def assert_owner(conversation: Conversation, authenticated_user_id: str) -> None:
    """Owner guard cho mọi đường đọc thread — ràng buộc "0% lộ dữ liệu khách khác".

    Transcript chứa dữ liệu cá nhân khách gõ tự do (số tài khoản, số điện thoại
    người khác) nên đây không phải thủ tục: `ND13-PDPA-KHONGTIETLO` áp nguyên cho
    kênh chat.
    """
    denial = guard_owner(conversation.customer_id, authenticated_user_id, log_activity_hook=log_activity)
    if denial is not None:
        raise ConversationOwnerError("Bạn không có quyền xem đoạn hội thoại này")


# ---------------------------------------------------------------- ghi


def _next_seq(session: Session, conversation_id: str) -> int:
    current = session.scalar(select(func.max(Message.seq)).where(Message.conversation_id == conversation_id))
    return int(current or 0) + 1


def _next_conversation_created_at(session: Session, customer_id: str) -> datetime:
    """Sinh thời điểm tăng nghiêm ngặt cho các thread của cùng một khách.

    Một số filesystem/driver làm tròn timestamp, khiến hai thread tạo liên tiếp
    có cùng ``created_at`` và truy vấn resume trả kết quả không xác định. Giữ
    độ tăng tối thiểu một microsecond để thứ tự mới nhất ổn định trên cả SQLite
    và PostgreSQL.
    """
    now = datetime.now(UTC)
    latest = session.scalar(select(func.max(Conversation.created_at)).where(Conversation.customer_id == customer_id))
    if latest is None:
        return now
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=UTC)
    return max(now, latest + timedelta(microseconds=1))


def create_conversation(
    session: Session,
    *,
    customer_id: str,
    conversation_type: ConversationType | str = ConversationType.COMPLAINT_INTAKE,
    parent_ticket_id: str | None = None,
    conversation_id: str | None = None,
) -> Conversation:
    """Mở một đoạn chat mới. Chưa có ticket — `ticket_id` gắn sau, khi ticket ra đời.

    `parent_ticket_id` chỉ có ở thread khiếu nại lại: thread `ENDED` không mở lại
    được nên khiếu nại lại luôn là thread mới nối về ticket cũ (I15).
    """
    c_type = ConversationType(conversation_type)
    if c_type == ConversationType.POLICY_QA and parent_ticket_id is not None:
        raise InvalidConversationTypeError("Hội thoại hỏi đáp chính sách không nhận parent_ticket_id")

    conversation = Conversation(
        conversation_id=conversation_id or f"CNV-{uuid4().hex[:8].upper()}",
        customer_id=customer_id,
        conversation_type=c_type,
        ticket_id=None,
        parent_ticket_id=parent_ticket_id,
        phase=ConversationPhase.OPEN,
        created_at=_next_conversation_created_at(session, customer_id),
    )
    session.add(conversation)
    session.flush()
    return conversation


def attach_ticket(session: Session, conversation_id: str, ticket_id: str) -> Conversation:
    """Gắn ticket vừa tạo vào thread đang mở.

    Chat **không có đường tạo ticket riêng** — ticket vẫn đi qua đúng đường của
    form (`POST /complaints`), nên hàm này chỉ nối, không tạo. Hai đường tạo
    ticket nghĩa là hai chỗ gán `workflow_version_id` và hai chỗ để quên nó.
    """
    conversation = require_conversation(session, conversation_id)
    if conversation.conversation_type != ConversationType.COMPLAINT_INTAKE:
        raise InvalidConversationTypeError(
            f"Đoạn hội thoại {conversation_id} là loại {conversation.conversation_type.value}, không thể gắn ticket. Chỉ complaint_intake mới được gắn ticket."
        )
    if conversation.ticket_id == ticket_id:
        return conversation
    if conversation.ticket_id is not None:
        raise TicketAlreadyLinkedError(
            f"Đoạn hội thoại {conversation_id} đã gắn ticket {conversation.ticket_id}",
            error_code="CONVERSATION_ALREADY_LINKED",
        )
    existing = get_conversation_by_ticket(session, ticket_id)
    if existing is not None:
        raise TicketAlreadyLinkedError(f"Ticket {ticket_id} đã có đoạn hội thoại {existing.conversation_id}")
    conversation.ticket_id = ticket_id
    session.flush()
    return conversation


def _assert_writable(conversation: Conversation) -> None:
    """Chỗ bất biến I13 sống. Chặn ở đây, không chỉ ở giao diện."""
    if conversation.phase is ConversationPhase.ENDED:
        raise ConversationEndedError("Đoạn hội thoại đã kết thúc. Quý khách vui lòng mở yêu cầu mới.")
    if conversation.phase is ConversationPhase.LOCKED:
        raise ConversationLockedError("Yêu cầu đang được xử lý, đoạn hội thoại tạm khóa cho tới khi có kết quả.")


def append_message(
    session: Session,
    conversation_id: str,
    *,
    role: MessageRole | str,
    body: str,
    authenticated_user_id: str | None = None,
    ticket_state: str | None = None,
    allow_system: bool = False,
) -> Message:
    """Ghi thêm một lượt của khách, agent hoặc hệ thống. Đây là đường R1/R2/R4 dùng.

    Chỉ ghi được khi thread ở pha `OPEN`. `LOCKED` và `ENDED` đều ném lỗi trước
    khi câu hỏi kịp tới LLM — đó là điểm mấu chốt: guardrail kiểm được bằng một
    assertion tầng API chứ không phải bằng cách chấm điểm văn bản LLM sinh.
    """
    message_role = MessageRole(role)
    if message_role is MessageRole.SYSTEM and not allow_system:
        # Message hệ thống chỉ đến từ hook S-12 hoặc caller nội bộ được phép.
        raise ConversationError(
            "Message hệ thống chỉ được sinh bởi hook đẩy thông báo hoặc tiến trình hợp lệ",
            error_code="SYSTEM_MESSAGE_NOT_ALLOWED",
        )

    conversation = require_conversation(session, conversation_id)
    if authenticated_user_id is not None:
        assert_owner(conversation, authenticated_user_id)
    _assert_writable(conversation)
    return _insert_message(session, conversation, role=message_role, body=body, ticket_state=ticket_state)


def _insert_message(
    session: Session,
    conversation: Conversation,
    *,
    role: MessageRole,
    body: str,
    ticket_state: str | None = None,
) -> Message:
    message = Message(
        message_id=f"MSG-{uuid4().hex[:10].upper()}",
        conversation_id=conversation.conversation_id,
        seq=_next_seq(session, conversation.conversation_id),
        role=role,
        body=body,
        created_at=datetime.now(UTC),
        ticket_state=ticket_state,
    )
    session.add(message)
    session.flush()
    return message


def push_system_message(
    session: Session,
    conversation: Conversation,
    *,
    body: str,
    ticket_state: str | None = None,
) -> Message | None:
    """Đẩy một message hệ thống, kể cả khi thread đang `LOCKED`.

    `LOCKED` khóa **ô nhập của khách**, không khóa đường báo kết quả — nếu không
    thì không có cách nào đóng thread. `ENDED` thì không nhận gì nữa (I15).

    Trả `None` khi message cho `(thread, ticket_state)` này đã tồn tại: engine
    chạy lại không được đẻ message trùng.
    """
    if conversation.phase is ConversationPhase.ENDED:
        return None
    if ticket_state is not None and _system_message_exists(session, conversation.conversation_id, ticket_state):
        return None
    return _insert_message(session, conversation, role=MessageRole.SYSTEM, body=body, ticket_state=ticket_state)


def _system_message_exists(session: Session, conversation_id: str, ticket_state: str) -> bool:
    return (
        session.scalar(
            select(Message.message_id).where(
                Message.conversation_id == conversation_id,
                Message.ticket_state == ticket_state,
            )
        )
        is not None
    )


def _apply_phase(session: Session, conversation: Conversation, ticket_state: str) -> None:
    """Chuyển pha theo `target_state`. Không có transition nào ra khỏi `ENDED`."""
    if conversation.phase is ConversationPhase.ENDED:
        return

    target = phase_for_ticket_state(ticket_state)
    if target is ConversationPhase.LOCKED:
        conversation.phase = ConversationPhase.LOCKED
        conversation.locked_reason = ticket_state
        # R3: đúng thời điểm transcript trở thành bất biến. Không sinh lại khi
        # nhân viên mở case; cả hai người duyệt phải đọc cùng một bản.
        from src.services.conversation_summary_service import ensure_summary

        ensure_summary(session, conversation)
    elif target is ConversationPhase.ENDED:
        conversation.phase = ConversationPhase.ENDED
        conversation.ended_at = datetime.now(UTC)
    session.flush()


# ---------------------------------------------------------------- seam S-12


def notify_ticket_state_change(ticket_id: str, ticket: dict[str, Any]) -> None:
    """Hook S-12: ticket đổi trạng thái → message vào **đúng** thread → chuyển pha.

    Bốn ràng buộc, cả bốn đều nằm trong thân hàm này:

    * **Nội dung** lấy nguyên từ `generate_cskh_response_node`, không soạn mới.
    * **Idempotency** — một `(ticket_id, target_state)` sinh đúng một message.
    * **Ticket không có thread** (đến từ form) thì không đẩy. Trạng thái hợp lệ.
    * **Owner guard** — đẩy nhầm thread là lộ dữ liệu khách khác, vi phạm thẳng
      ràng buộc gốc thứ ba của v1.

    Nuốt lỗi hạ tầng có chủ đích, giống `_sync_persistent_ticket`: kênh thông báo
    hỏng không được phép làm hỏng việc xử lý khiếu nại đang chạy. Nhưng phải kêu
    lên — thread treo ở `LOCKED` sau khi ticket đã kết thúc là fail của G12.
    """
    state = ticket.get("state")
    if not state or state not in NOTIFIABLE_STATES:
        return

    audit: dict[str, Any] | None = None
    try:
        with SessionLocal.begin() as session:
            conversation = get_conversation_by_ticket(session, ticket_id)
            if conversation is None:
                # Ticket đến từ form khiếu nại. Không có thread để báo về.
                return

            ticket_customer_id = ticket.get("customer_id") or ticket.get("authenticated_user_id")
            if conversation.customer_id != ticket_customer_id:
                logger.error(
                    "Chặn đẩy thông báo: thread %s thuộc khách %s nhưng ticket %s thuộc khách %s",
                    conversation.conversation_id,
                    conversation.customer_id,
                    ticket_id,
                    ticket_customer_id,
                )
                audit = {
                    "action": "conversation_push_denied",
                    "conversation_id": conversation.conversation_id,
                    "summary": "Chặn đẩy thông báo: thread không thuộc chủ ticket",
                }
            else:
                audit = _deliver_state_change(session, conversation, ticket, state)
    except SQLAlchemyError as exc:
        logger.error("Không đẩy được thông báo trạng thái %s cho ticket %s: %s", state, ticket_id, exc)
        return

    if audit is not None:
        # Ghi nhật ký **sau khi** transaction hội thoại đã đóng.
        #
        # `log_activity` mở session của riêng nó. Gọi nó khi transaction ở trên
        # còn mở thì trên SQLite câu INSERT phải chờ khóa ghi cho tới khi hết
        # thời gian chờ, rồi **mất luôn dòng nhật ký** — nuốt lỗi có chủ đích của
        # `logging_service` biến một deadlock thành một cảnh báo. Mất vết là mất
        # bằng chứng, nên thứ tự hai lời gọi này không phải chuyện phong cách.
        log_activity(
            ticket_id=ticket_id,
            actor="SYSTEM",
            action=audit["action"],
            input_data={"conversation_id": audit["conversation_id"], "ticket_state": state},
            output_summary=audit["summary"],
        )


def _deliver_state_change(
    session: Session,
    conversation: Conversation,
    ticket: dict[str, Any],
    state: str,
) -> dict[str, Any] | None:
    """Đẩy message rồi mới chuyển pha — message hệ thống luôn là lượt cuối trước `ENDED`.

    Trả về mô tả dòng nhật ký cần ghi, để bên gọi ghi sau khi transaction đóng.
    """
    from src.agents.nodes.response_node import build_cskh_response

    if conversation.phase is ConversationPhase.ENDED:
        if phase_for_ticket_state(state) is ConversationPhase.LOCKED:
            # Ticket quay lại trạng thái chờ sau khi thread đã đóng — đường duy
            # nhất tới đây là khiếu nại lại, vì `POST /tickets/{id}/appeal` dùng
            # lại chính ticket cũ trong khi ADR-008 §7 nói khiếu nại lại đi bằng
            # thread MỚI. Kết quả: khách không nhận được thông báo nào cho lượt
            # khiếu nại lại của mình.
            #
            # Không tự chữa ở đây: gỡ nút thắt này là quyết định thread mới mang
            # `ticket_id` nào, và câu đó thuộc về seam giữa R1 (nút khiếu nại
            # lại) và R4 (endpoint appeal). Kêu lên để nó không hỏng im lặng —
            # đây đúng là chỉ số G12 "0 thread còn treo sau khi ticket kết thúc".
            logger.warning(
                "Ticket %s trở lại trạng thái %s nhưng thread %s đã ENDED — khách không nhận được thông báo",
                conversation.ticket_id,
                state,
                conversation.conversation_id,
            )
        return None

    should_push = state not in SILENT_LOCKING_STATES and state != EXECUTION_FAILED_KEEPS_LOCKED
    pushed = None
    if should_push:
        pushed = push_system_message(session, conversation, body=build_cskh_response(ticket), ticket_state=state)

    _apply_phase(session, conversation, state)

    if pushed is None:
        return None
    return {
        "action": "conversation_notify",
        "conversation_id": conversation.conversation_id,
        "summary": f"Đẩy thông báo trạng thái {state}, thread chuyển {conversation.phase.value}",
    }


# ---------------------------------------------------------------- fixture demo


def _parse_fixture_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def seed_conversations(bind: Engine | None = None, *, fixture: Path | None = None) -> dict[str, int]:
    """Nạp `data/seed_conversations.json` để R1 và R3 dựng giao diện trên dữ liệu thật.

    Bỏ qua thread đã có: message là append-only nên không có đường ghi đè, và một
    lần seed lại không được phép làm transcript dài gấp đôi.
    """
    path = fixture or FIXTURE_PATH
    if not path.exists():
        return {"conversations": 0, "messages": 0}

    payload = json.loads(path.read_text(encoding="utf-8"))
    inserted_threads = 0
    inserted_messages = 0

    with _open_session(bind) as session:
        known_customers = _known_customer_ids(session)
        for item in payload.get("conversations", []):
            conversation_id = str(item["conversation_id"])
            if session.get(Conversation, conversation_id) is not None:
                continue
            if known_customers and item["customer_id"] not in known_customers:
                logger.warning(
                    "Bỏ qua thread %s: khách %s chưa có trong dữ liệu mẫu", conversation_id, item["customer_id"]
                )
                continue
            session.add(
                Conversation(
                    conversation_id=conversation_id,
                    customer_id=item["customer_id"],
                    conversation_type=ConversationType(item.get("conversation_type", "complaint_intake")),
                    ticket_id=item.get("ticket_id"),
                    parent_ticket_id=item.get("parent_ticket_id"),
                    phase=ConversationPhase(item["phase"]),
                    locked_reason=item.get("locked_reason"),
                    created_at=_parse_fixture_datetime(item.get("created_at")) or datetime.now(UTC),
                    ended_at=_parse_fixture_datetime(item.get("ended_at")),
                )
            )
            inserted_threads += 1
            for index, raw in enumerate(item.get("messages", []), start=1):
                session.add(
                    Message(
                        message_id=str(raw["message_id"]),
                        conversation_id=conversation_id,
                        seq=index,
                        role=MessageRole(raw["role"]),
                        body=raw["body"],
                        created_at=_parse_fixture_datetime(raw.get("created_at")) or datetime.now(UTC),
                        ticket_state=raw.get("ticket_state"),
                    )
                )
                inserted_messages += 1
        session.flush()

    return {"conversations": inserted_threads, "messages": inserted_messages}


@contextmanager
def _open_session(bind: Engine | None) -> Iterator[Session]:
    """Session có transaction, dùng chung cho đường seed CLI lẫn đường khởi động app.

    `sessionmaker.begin()` trả về Session còn `Session.begin()` trả về
    SessionTransaction — hai kiểu khác nhau cho cùng một cú pháp `with`. Bọc lại
    ở đây để chỗ gọi không phải nhớ điều đó.
    """
    if bind is None:
        with SessionLocal.begin() as session:
            yield session
        return
    with Session(bind=bind) as session, session.begin():
        yield session


def _known_customer_ids(session: Session) -> set[str]:
    """Fixture chỉ nạp được cho khách đã tồn tại — `conversation.customer_id` có khóa ngoại."""
    try:
        from src.models.customer import Customer

        return set(session.scalars(select(Customer.customer_id)).all())
    except SQLAlchemyError as exc:
        logger.warning("Không đọc được danh sách khách hàng khi seed hội thoại: %s", exc)
        return set()


def seed_conversations_if_enabled(bind: Engine | None = None) -> dict[str, int]:
    """Chỉ nạp fixture khi bật cờ demo, giống `seed_tickets.json` của v1."""
    if os.getenv("ENABLE_DEMO_FIXTURES", "false").lower() != "true":
        return {"conversations": 0, "messages": 0}
    return seed_conversations(bind)
