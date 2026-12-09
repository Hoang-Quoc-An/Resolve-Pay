"""Hai endpoint của Agent tiếp nhận khiếu nại nhiều lượt — R2 sở hữu.

`POST /conversations/{id}/intake/turn`     — một lượt hội thoại
`POST /conversations/{id}/intake/confirm`  — xác nhận cuối, tạo đúng một ticket

Tách khỏi `src/api/conversations.py` (của R1) có chủ đích: file đó là đường đọc
và ghi transcript chung cho **cả hai** loại hội thoại, còn ở đây là luật riêng
của luồng khiếu nại. Hai bên dùng chung đúng một cơ chế nhận diện người gọi và
đúng một bảng mã lỗi, để 403/409 khách nhận được không phụ thuộc vào endpoint nào
bắt lỗi.

Ranh giới quan trọng nhất của file này: **`/turn` không tạo ticket**. Khách gõ
"đồng ý" cũng không tạo. Chỉ `/confirm` với đúng `confirmation_token` mới tạo.
"""

from __future__ import annotations

import logging
from typing import Annotated, NoReturn

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

# `_resolve_reader` là đường nhận diện người gọi duy nhất của kênh hội thoại: nó
# phân biệt phiên khách với phiên nhân viên và giữ lối `X-User-Id` của bộ test.
# Dựng lại một bản thứ hai ở đây nghĩa là có hai định nghĩa "ai là chủ thread".
from src.api.conversations import (
    ConversationReader,
    _resolve_reader,
    raise_conversation_http_error,
)
from src.models.schemas import IntakeConfirmRequest, IntakeTurnRequest, IntakeTurnResponse
from src.services.assistant_intake_service import (
    IntakeActionError,
    IntakeAlreadySubmittedError,
    IntakeCandidateError,
    IntakeConfirmationMismatchError,
    IntakeError,
    IntakeStepError,
    confirm_submission,
    run_turn,
)
from src.services.conversation_service import ConversationError
from src.services.db import get_db

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Assistant intake"])

#: Mã lỗi nghiệp vụ của agent tiếp nhận → mã HTTP.
_STATUS_BY_ERROR: dict[type[IntakeError], int] = {
    IntakeAlreadySubmittedError: status.HTTP_409_CONFLICT,
    IntakeStepError: status.HTTP_409_CONFLICT,
    IntakeConfirmationMismatchError: status.HTTP_409_CONFLICT,
    IntakeCandidateError: status.HTTP_400_BAD_REQUEST,
    IntakeActionError: status.HTTP_400_BAD_REQUEST,
}


def _raise_intake_http_error(exc: IntakeError) -> NoReturn:
    raise HTTPException(
        status_code=_STATUS_BY_ERROR.get(type(exc), status.HTTP_400_BAD_REQUEST),
        detail={"error_code": exc.error_code, "message": exc.message},
    ) from exc


def _require_customer(reader: ConversationReader) -> str:
    """Chỉ chủ thread mới tiếp nhận được. Nhân viên đọc transcript, không gõ hộ khách.

    Một ticket tạo từ phiên nhân viên sẽ mang `customer_id` của khách nhưng
    không có lượt xác nhận nào của chính khách — đúng thứ mà bản xác nhận cuối
    sinh ra để ngăn.
    """
    if reader.is_staff or not reader.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "CUSTOMER_ONLY", "message": "Chỉ khách hàng chủ đoạn hội thoại dùng được trợ lý"},
        )
    return reader.customer_id


@router.post(
    "/conversations/{conversation_id}/intake/turn",
    response_model=IntakeTurnResponse,
    status_code=status.HTTP_200_OK,
)
async def intake_turn(
    conversation_id: str,
    request: IntakeTurnRequest,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> IntakeTurnResponse:
    """Một lượt tiếp nhận: nhận text và/hoặc thao tác, trả bước kế tiếp.

    Không bao giờ tạo ticket. Gọi với body rỗng để lấy lại bước hiện tại sau khi
    tải lại trang.
    """
    customer_id = _require_customer(reader)
    try:
        return await run_turn(
            db,
            conversation_id=conversation_id,
            authenticated_user_id=customer_id,
            text=request.text,
            action=request.action,
        )
    except ConversationError as exc:
        db.rollback()
        raise_conversation_http_error(exc)
    except IntakeError as exc:
        db.rollback()
        _raise_intake_http_error(exc)


@router.post(
    "/conversations/{conversation_id}/intake/confirm",
    response_model=IntakeTurnResponse,
    status_code=status.HTTP_200_OK,
)
async def intake_confirm(
    conversation_id: str,
    request: IntakeConfirmRequest,
    background_tasks: BackgroundTasks,
    db: Annotated[Session, Depends(get_db)],
    reader: Annotated[ConversationReader, Depends(_resolve_reader)],
) -> IntakeTurnResponse:
    """Xác nhận cuối: tạo ticket, gắn vào thread, khóa chat và kích hoạt engine.

    Idempotent theo `confirmation_token`: bấm lại, refresh hay retry đều trả về
    đúng ticket đã tạo chứ không tạo ticket thứ hai.
    """
    customer_id = _require_customer(reader)
    try:
        submission = confirm_submission(
            db,
            conversation_id=conversation_id,
            authenticated_user_id=customer_id,
            confirmation_token=request.confirmation_token,
        )
    except ConversationError as exc:
        db.rollback()
        raise_conversation_http_error(exc)
    except IntakeError as exc:
        db.rollback()
        _raise_intake_http_error(exc)

    if submission.created:
        _schedule_investigation(background_tasks, submission.ticket_id, submission.ticket_state)
    return submission.response


def _schedule_investigation(background_tasks: BackgroundTasks, ticket_id: str, ticket_state: str) -> None:
    """Đưa ticket vừa tiếp nhận vào đúng đường điều tra của form (`POST /tickets`).

    Chỉ ticket ở `NEW` mới có đường này. `other_problem` được tiếp nhận thẳng vào
    `PENDING_HUMAN_REVIEW` — nó chờ người, không chờ engine, và gọi dispatch cho
    nó chỉ nhận về `ALREADY_PROCESSING`.
    """
    from src.agents.state import TicketState

    if ticket_state != TicketState.NEW.value:
        return
    background_tasks.add_task(_run_investigation, ticket_id)


async def _run_investigation(ticket_id: str) -> None:
    from src.api.tickets import dispatch_ticket
    from src.models.schemas import TicketCreateRequest

    try:
        # `dispatch_ticket` tự quyết định chạy nền hay chạy đồng bộ. Ở đây đã là
        # tác vụ nền nên `BackgroundTasks` rỗng được thực thi ngay sau khi trả về.
        nested = BackgroundTasks()
        await dispatch_ticket(TicketCreateRequest(ticket_id=ticket_id), nested)
        await nested()
    except Exception as exc:
        # Engine hỏng không được phép làm mất ticket đã tiếp nhận: hồ sơ vẫn nằm
        # trong DB và vẫn xử lý tay được. Nhưng phải kêu lên, vì thread đang
        # `LOCKED` chờ một thông báo sẽ không bao giờ tới.
        logger.exception("Không kích hoạt được engine cho ticket %s vừa tạo từ kênh hội thoại", ticket_id)
        del exc
