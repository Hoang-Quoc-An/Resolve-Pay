"""Router hỏi đáp chính sách đa lượt theo thread hội thoại (Role 4 - Policy Conversation API).

`POST /api/v1/conversations/{conversation_id}/policy/turn` — thực hiện một lượt hỏi đáp chính sách

Nguyên tắc bất biến & an toàn tài nguyên (Zero Memory-Leak & Multi-Worker Safe):
1. Chỉ phục vụ hội thoại loại `policy_qa`. Chặn các thao tác gán ticket hoặc gọi nhầm vào thread khiếu nại.
2. Context memory chỉ lấy tối đa N lượt của ĐÚNG `conversation_id` hiện tại, không mang dữ liệu xuyên thread.
3. Mọi lượt đọc và ghi đều tuân thủ Owner Guard (ND13-PDPA-KHONGTIETLO).
4. Không dùng biến khóa in-memory toàn cục trong Python (tránh Memory Leak và hoạt động an toàn trên môi trường multi-worker).
5. Atomic Turn Execution: Tính toán RAG trước và ghi nhận cả tin nhắn của khách và Agent trong một transaction nguyên tử duy nhất (< 2ms).
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.api.conversations import (
    ConversationReader,
    _as_iso,
    _authorise,
    _resolve_reader,
    raise_conversation_http_error,
)
from src.models.conversation import (
    ConversationPhase,
    ConversationType,
    MessageRole,
    MessageView,
)
from src.services.conversation_service import (
    ConversationError,
    InvalidConversationTypeError,
    _assert_writable,
    append_message,
    list_messages,
    require_conversation,
)
from src.services.db import get_db
from src.services.rag_service import query_policy_chat

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Policy Conversation"])


class PolicyTurnRequest(BaseModel):
    """Payload gửi một câu hỏi chính sách vào thread."""

    text: str = Field(..., min_length=1, max_length=5000, description="Nội dung câu hỏi của khách hàng")


class PolicyCitationView(BaseModel):
    """Căn cứ trích dẫn chính sách trả về cho khách hàng."""

    clause_code: str
    citation_customer: str | None = None
    source_doc: str | None = None
    page: int | None = None
    excerpt: str | None = None


class PolicyTurnResponse(BaseModel):
    """Kết quả phản hồi của một lượt hỏi đáp chính sách."""

    conversation_id: str
    phase: str
    can_send_message: bool
    answer: str
    citations: list[PolicyCitationView] = Field(default_factory=list)
    messages: list[MessageView] = Field(default_factory=list)


def _require_customer(reader: ConversationReader) -> str:
    """Chỉ khách hàng chủ thread mới gửi câu hỏi chính sách."""
    if reader.is_staff or not reader.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "CUSTOMER_ONLY",
                "message": "Chỉ khách hàng chủ đoạn hội thoại mới có thể gửi tin nhắn",
            },
        )
    return reader.customer_id


@router.post(
    "/conversations/{conversation_id}/policy/turn",
    response_model=PolicyTurnResponse,
    status_code=status.HTTP_200_OK,
)
async def policy_conversation_turn(
    conversation_id: str,
    request: PolicyTurnRequest,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> PolicyTurnResponse:
    """Xử lý một lượt hỏi đáp chính sách trong đoạn hội thoại `policy_qa`."""
    customer_id = _require_customer(reader)

    try:
        conversation = require_conversation(db, conversation_id)
        _authorise(db, conversation, reader)
        _assert_writable(conversation)

        # 1. Kiểm tra đúng loại hội thoại
        if conversation.conversation_type != ConversationType.POLICY_QA:
            raise InvalidConversationTypeError(
                f"Đoạn hội thoại {conversation_id} là {conversation.conversation_type.value}, không phải policy_qa"
            )

        # 2. Đọc lịch sử tin nhắn của đúng thread này làm context (chỉ đọc)
        prior_messages = list_messages(db, conversation_id)
        context = [m.body for m in prior_messages if m.role in (MessageRole.CUSTOMER, MessageRole.AGENT)][-4:]

        # 3. Tính toán câu trả lời RAG trước (ngoài write transaction của DB)
        try:
            rag_res = query_policy_chat(
                user_query=request.text,
                audience="customer",
                allow_ticket_lookup=False,
                conversation_context=context,
            )
            answer_text = rag_res.get("answer", "")
            raw_citations = rag_res.get("citations", [])
        except Exception as exc:
            logger.error("Lỗi khi xử lý RAG chat trong thread %s: %s", conversation_id, exc)
            answer_text = (
                "Dạ hệ thống đang tạm thời gián đoạn tra cứu chính sách. Quý khách vui lòng thử lại sau giây lát."
            )
            raw_citations = []

        # 4. Ghi nhận cả Customer message & Agent message trong một transaction nguyên tử duy nhất (< 2ms)
        append_message(
            db,
            conversation_id,
            role=MessageRole.CUSTOMER,
            body=request.text,
            authenticated_user_id=customer_id,
        )
        append_message(
            db,
            conversation_id,
            role=MessageRole.AGENT,
            body=answer_text,
            authenticated_user_id=customer_id,
        )
        db.commit()

        # 5. Lấy toàn bộ transcript đã cập nhật đầy đủ
        updated_messages = list_messages(db, conversation_id)
        msg_views = [
            MessageView(
                message_id=m.message_id,
                role=m.role,
                body=m.body,
                created_at=_as_iso(m.created_at) or "",
                ticket_state=m.ticket_state,
            )
            for m in updated_messages
        ]

        citation_views = [
            PolicyCitationView(
                clause_code=str(c.get("clause_code") or ""),
                citation_customer=c.get("citation_customer"),
                source_doc=c.get("source_doc"),
                page=c.get("page"),
                excerpt=c.get("excerpt"),
            )
            for c in raw_citations
        ]

        return PolicyTurnResponse(
            conversation_id=conversation_id,
            phase=conversation.phase.value,
            can_send_message=conversation.phase is ConversationPhase.OPEN,
            answer=answer_text,
            citations=citation_views,
            messages=msg_views,
        )

    except ConversationError as exc:
        db.rollback()
        raise_conversation_http_error(exc)
