"""Đường đọc đoạn hội thoại — R2 sở hữu.

`GET /conversations/{id}` · `GET /tickets/{id}/conversation`

Đường **ghi** (mở thread, gửi lượt của khách) là của R1; nó gọi
`src/services/conversation_service.py`, nơi luật khóa thread sống. Hai bên dùng
chung một bộ mã lỗi qua `raise_conversation_http_error` ở dưới, để 409 mà khách
nhận được không phụ thuộc vào chỗ nào bắt lỗi.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.agents.state import TicketState
from src.api.transactions import get_authenticated_user_id
from src.middleware.rbac import ROLE_LEVELS, resolve_approver_credential
from src.models.conversation import (
    Conversation,
    ConversationPhase,
    ConversationSummary,
    ConversationSummaryView,
    ConversationType,
    ConversationView,
    MessageRole,
    MessageView,
)
from src.models.ticket import Ticket
from src.services.approval_service import get_approver
from src.services.conversation_service import (
    ConversationEndedError,
    ConversationError,
    ConversationLockedError,
    ConversationNotFoundError,
    ConversationOwnerError,
    InvalidConversationTypeError,
    TicketAlreadyLinkedError,
    append_message,
    assert_owner,
    attach_ticket,
    create_conversation,
    get_conversation,
    get_conversation_by_ticket,
    get_latest_conversation,
    list_conversations,
    list_messages,
)
from src.services.conversation_summary_service import ConversationSummaryNotReadyError, ensure_summary, get_summary
from src.services.db import get_db

router = APIRouter(tags=["Conversations"])


class ConversationCreateRequest(BaseModel):
    """Payload tạo mới đoạn hội thoại."""

    customer_id: str | None = None
    conversation_type: ConversationType = ConversationType.COMPLAINT_INTAKE
    parent_ticket_id: str | None = None


class MessageCreateRequest(BaseModel):
    """Payload gửi tin nhắn trong đoạn hội thoại."""

    body: str = Field(..., min_length=1, max_length=5000)


class AttachTicketRequest(BaseModel):
    """Payload gắn ticket vào đoạn hội thoại."""

    ticket_id: str = Field(..., min_length=1)


#: Mã lỗi nghiệp vụ → mã HTTP. Một bảng duy nhất cho cả R1 lẫn R2.
_STATUS_BY_ERROR: dict[type[ConversationError], int] = {
    ConversationNotFoundError: status.HTTP_404_NOT_FOUND,
    ConversationOwnerError: status.HTTP_403_FORBIDDEN,
    ConversationLockedError: status.HTTP_409_CONFLICT,
    ConversationEndedError: status.HTTP_409_CONFLICT,
    TicketAlreadyLinkedError: status.HTTP_409_CONFLICT,
    InvalidConversationTypeError: status.HTTP_409_CONFLICT,
}


def raise_conversation_http_error(exc: ConversationError) -> NoReturn:
    """Đổi lỗi nghiệp vụ của kênh hội thoại thành `HTTPException` chuẩn của dự án."""
    raise HTTPException(
        status_code=_STATUS_BY_ERROR.get(type(exc), status.HTTP_400_BAD_REQUEST),
        detail={"error_code": exc.error_code, "message": exc.message},
    ) from exc


def _http_error(status_code: int, error_code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error_code": error_code, "message": message})


def _as_iso(value: datetime | None) -> str | None:
    """SQLite trả về datetime không mang múi giờ; coi mọi giá trị đã lưu là UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ConversationReader:
    """Ai đang đọc: khách hàng chủ thread, hay nhân viên cổng nội bộ."""

    def __init__(self, *, customer_id: str | None = None, staff_role: str | None = None) -> None:
        self.customer_id = customer_id
        self.staff_role = staff_role

    @property
    def is_staff(self) -> bool:
        return self.staff_role is not None

    @property
    def may_read_fraud_case(self) -> bool:
        """Hồ sơ nghi vấn gian lận: cùng quyền với ticket, không nới ra cho thread."""
        return ROLE_LEVELS.get(self.staff_role or "", 0) >= ROLE_LEVELS["staff_l4"]


def _resolve_reader(
    authorization: Annotated[str | None, Header()] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> ConversationReader:
    """Nhận cả phiên khách hàng lẫn phiên nhân viên trên cùng một đường đọc.

    Thử phiên nhân viên trước: `resolve_approver_credential` trả lại chuỗi thô khi
    token không phải của cổng nhân viên, nên `get_approver` là phép kiểm thật sự.
    """
    credential = resolve_approver_credential(authorization)
    approver = get_approver(credential) if credential else None
    if approver is not None:
        return ConversationReader(staff_role=approver.role.value)

    if os.getenv("TESTING", "false").lower() == "true" and x_user_id:
        return ConversationReader(customer_id=x_user_id)
    return ConversationReader(customer_id=get_authenticated_user_id(authorization))


def _ticket_state(db: Session, ticket_id: str | None) -> str | None:
    if not ticket_id:
        return None
    return db.scalar(select(Ticket.state).where(Ticket.ticket_id == ticket_id))


def _authorise(db: Session, conversation: Conversation, reader: ConversationReader) -> None:
    """Owner guard cho khách, quyền theo trạng thái ticket cho nhân viên.

    Owner guard **không đủ** ở ca `ESCALATED_FRAUD`: chủ thread vẫn là khách, nên
    một phép kiểm chỉ nhìn `customer_id` sẽ mở hồ sơ an ninh cho mọi nhân viên.
    Thread đọc trạng thái từ hai nguồn vì thread demo có thể trỏ tới mã ticket
    chưa có bản ghi SQL: `locked_reason` của chính thread, và `ticket.state`.
    """
    fraud_case = conversation.locked_reason == TicketState.ESCALATED_FRAUD.value or (
        _ticket_state(db, conversation.ticket_id) == TicketState.ESCALATED_FRAUD.value
    )

    if reader.is_staff:
        if fraud_case and not reader.may_read_fraud_case:
            raise _http_error(
                status.HTTP_403_FORBIDDEN,
                "INSUFFICIENT_ROLE",
                "Chỉ bộ phận an ninh được xem hồ sơ nghi vấn gian lận",
            )
        return

    try:
        assert_owner(conversation, reader.customer_id or "")
    except ConversationOwnerError as exc:
        raise_conversation_http_error(exc)

    if fraud_case:
        # Khách vẫn là chủ thread nhưng hồ sơ đang ở bộ phận An ninh & Pháp chế.
        # Cùng quyền với ticket: `ESCALATED_FRAUD` chỉ `security_officer` xem được.
        raise _http_error(
            status.HTTP_403_FORBIDDEN,
            "INSUFFICIENT_ROLE",
            "Hồ sơ đang được bộ phận chuyên trách thẩm định",
        )


def _to_view(db: Session, conversation: Conversation) -> ConversationView:
    return ConversationView(
        conversation_id=conversation.conversation_id,
        customer_id=conversation.customer_id,
        conversation_type=conversation.conversation_type,
        ticket_id=conversation.ticket_id,
        parent_ticket_id=conversation.parent_ticket_id,
        phase=conversation.phase,
        locked_reason=conversation.locked_reason,
        can_send_message=conversation.phase is ConversationPhase.OPEN,
        created_at=_as_iso(conversation.created_at) or "",
        ended_at=_as_iso(conversation.ended_at),
        messages=[
            MessageView(
                message_id=message.message_id,
                role=message.role,
                body=message.body,
                created_at=_as_iso(message.created_at) or "",
                ticket_state=message.ticket_state,
            )
            for message in list_messages(db, conversation.conversation_id)
        ],
    )


def _summary_to_view(summary: ConversationSummary) -> ConversationSummaryView:
    created = _as_iso(summary.created_at)
    return ConversationSummaryView(
        conversation_id=summary.conversation_id,
        body=summary.body,
        message_count=summary.message_count,
        created_at=created or "",
    )


@router.get("/conversations/latest", response_model=ConversationView)
async def read_latest_conversation(
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
    type: Annotated[ConversationType | None, Query(alias="type")] = None,
) -> ConversationView:
    """Lấy đoạn hội thoại gần nhất của chính khách hàng đăng nhập (hỗ trợ resume)."""
    if reader.is_staff:
        raise _http_error(status.HTTP_403_FORBIDDEN, "CUSTOMER_ONLY", "Chỉ khách hàng mới có hội thoại gần nhất")
    customer_id = reader.customer_id
    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "UNAUTHORIZED", "message": "Yêu cầu đăng nhập hoặc xác thực khách hàng"},
        )
    conversation = get_latest_conversation(db, customer_id=customer_id, conversation_type=type)
    if conversation is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_FOUND",
            "Chưa có đoạn hội thoại nào phù hợp",
        )
    _authorise(db, conversation, reader)
    return _to_view(db, conversation)


@router.get("/conversations", response_model=list[ConversationView])
async def list_customer_conversations(
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
    type: Annotated[ConversationType | None, Query(alias="type")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ConversationView]:
    """Liệt kê danh sách các đoạn hội thoại của chính khách hàng đăng nhập."""
    if reader.is_staff:
        raise _http_error(status.HTTP_403_FORBIDDEN, "CUSTOMER_ONLY", "Chỉ khách hàng mới có danh sách hội thoại")
    customer_id = reader.customer_id
    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "UNAUTHORIZED", "message": "Yêu cầu đăng nhập hoặc xác thực khách hàng"},
        )
    conversations = list_conversations(db, customer_id=customer_id, conversation_type=type, limit=limit)
    return [_to_view(db, cnv) for cnv in conversations]


@router.get("/conversations/{conversation_id}", response_model=ConversationView)
async def read_conversation(
    conversation_id: str,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> ConversationView:
    """Đọc một đoạn hội thoại kèm transcript đầy đủ."""
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_FOUND",
            f"Không tìm thấy đoạn hội thoại {conversation_id}",
        )
    _authorise(db, conversation, reader)
    return _to_view(db, conversation)


@router.get("/tickets/{ticket_id}/conversation", response_model=ConversationView)
async def read_conversation_by_ticket(
    ticket_id: str,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> ConversationView:
    """Đoạn chat của một mã khiếu nại — đường R3 dùng để lấy transcript gốc.

    Ticket đến từ form không có thread. Đó là trạng thái hợp lệ chứ không phải
    lỗi cấu hình, nên `404` ở đây mang mã riêng để bên gọi phân biệt được với
    "mã khiếu nại không tồn tại".
    """
    conversation = get_conversation_by_ticket(db, ticket_id)
    if conversation is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_LINKED",
            f"Khiếu nại {ticket_id} không đến từ kênh hội thoại",
        )
    _authorise(db, conversation, reader)
    return _to_view(db, conversation)


@router.post(
    "/conversations/{conversation_id}/summary",
    response_model=ConversationSummaryView,
    status_code=status.HTTP_200_OK,
)
async def create_or_read_summary(
    conversation_id: str,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> ConversationSummaryView:
    """Tạo một lần rồi trả lại bản tóm tắt AI bất biến cho nhân viên.

    Transcript gốc vẫn là bằng chứng; endpoint này chỉ là một lớp đọc nhanh cho
    màn hình xử lý nội bộ, nên không mở cho khách hàng.
    """
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_FOUND",
            f"Không tìm thấy đoạn hội thoại {conversation_id}",
        )
    if not reader.is_staff:
        raise _http_error(status.HTTP_403_FORBIDDEN, "STAFF_ONLY", "Chỉ nhân viên được xem tóm tắt AI")
    _authorise(db, conversation, reader)

    summary = get_summary(db, conversation_id)
    if summary is not None:
        return _summary_to_view(summary)

    try:
        summary = ensure_summary(db, conversation)
        db.commit()
        return _summary_to_view(summary)
    except ConversationSummaryNotReadyError as exc:
        raise _http_error(status.HTTP_409_CONFLICT, "CONVERSATION_NOT_LOCKED", str(exc)) from exc


@router.post("/conversations", response_model=ConversationView, status_code=status.HTTP_201_CREATED)
async def open_conversation(
    request: ConversationCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> ConversationView:
    """Mở một đoạn hội thoại mới cho khách hàng."""
    if reader.is_staff:
        raise _http_error(status.HTTP_403_FORBIDDEN, "CUSTOMER_ONLY", "Nhân viên không thể mở hội thoại của khách")
    if request.customer_id and request.customer_id != reader.customer_id:
        raise _http_error(status.HTTP_403_FORBIDDEN, "NOT_OWNER", "Không thể mở hội thoại cho khách hàng khác")
    customer_id = reader.customer_id
    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "UNAUTHORIZED", "message": "Yêu cầu đăng nhập hoặc xác thực khách hàng"},
        )
    try:
        conversation = create_conversation(
            db,
            customer_id=customer_id,
            conversation_type=request.conversation_type,
            parent_ticket_id=request.parent_ticket_id,
        )
        db.commit()
        return _to_view(db, conversation)
    except ConversationError as exc:
        raise_conversation_http_error(exc)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageView,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: str,
    request: MessageCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> MessageView:
    """Gửi một tin nhắn vào đoạn hội thoại đang mở (Role 1)."""
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_FOUND",
            f"Không tìm thấy đoạn hội thoại {conversation_id}",
        )
    _authorise(db, conversation, reader)
    try:
        message = append_message(
            db,
            conversation_id,
            role=MessageRole.CUSTOMER,
            body=request.body,
            authenticated_user_id=reader.customer_id,
        )
        db.commit()
        return MessageView(
            message_id=message.message_id,
            role=message.role,
            body=message.body,
            created_at=_as_iso(message.created_at) or "",
            ticket_state=message.ticket_state,
        )
    except ConversationError as exc:
        raise_conversation_http_error(exc)


@router.post(
    "/conversations/{conversation_id}/attach",
    response_model=ConversationView,
    status_code=status.HTTP_200_OK,
)
async def link_ticket(
    conversation_id: str,
    request: AttachTicketRequest,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> ConversationView:
    """Gắn ticket vào đoạn hội thoại (sau khi tạo ticket qua đúng đường form)."""
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        raise _http_error(
            status.HTTP_404_NOT_FOUND,
            "CONVERSATION_NOT_FOUND",
            f"Không tìm thấy đoạn hội thoại {conversation_id}",
        )
    _authorise(db, conversation, reader)
    try:
        updated = attach_ticket(db, conversation_id, request.ticket_id)
        db.commit()
        return _to_view(db, updated)
    except ConversationError as exc:
        raise_conversation_http_error(exc)
