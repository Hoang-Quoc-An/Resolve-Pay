from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session

from src.agents.interpreter import get_active_workflow
from src.models.complaints import ComplaintCreateRequest, ComplaintCreateResponse
from src.models.return_request import ReturnRequest
from src.models.ticket import Ticket
from src.models.transaction import Transaction
from src.services.auth_service import AuthService
from src.services.db import engine, get_db, init_db, seed_database
from src.services.intake_schema_service import allowed_reason_codes, required_fields
from src.services.logging_service import log_activity
from src.services.state_machine import ticket_repo
from src.services.transaction_repository import TransactionRepository

router = APIRouter(tags=["Complaints"])
# Compatibility/read-model cache.  Persistent Ticket is authoritative.
created_complaints: dict[str, dict[str, object]] = {}


def _error(code: str, http_status: int) -> HTTPException:
    return HTTPException(http_status, detail={"error_code": code, "message": code})


def authenticated_user_id(authorization: str | None = Header(default=None)) -> str:
    if not authorization:
        raise _error("SESSION_EXPIRED", status.HTTP_401_UNAUTHORIZED)
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip():
        raise _error("SESSION_EXPIRED", status.HTTP_401_UNAUTHORIZED)
    try:
        return AuthService.decode_session_token(token.strip())["authenticated_user_id"]
    except Exception as exc:
        raise _error("SESSION_EXPIRED", status.HTTP_401_UNAUTHORIZED) from exc


@router.post("/complaints", response_model=ComplaintCreateResponse)
def create_complaint(
    request: ComplaintCreateRequest,
    customer_id: str = Depends(authenticated_user_id),
    db: Session = Depends(get_db),
) -> ComplaintCreateResponse:
    """Create a ticket only after all Role 1 validation gates have passed."""
    # ASGI test clients do not always run FastAPI lifespan hooks.  Bootstrap the
    # local demo fixture lazily once, while normal deployments use lifespan.
    needs_seed = not inspect(engine).has_table("transaction")
    init_db(engine)
    if needs_seed:
        seed_database(engine)
    # Danh mục và field bắt buộc lấy từ bản workflow đang chạy, không từ hằng
    # số trong mã: thêm một nhánh mới trong registry phải kèm đường cho khách
    # chọn vào nhánh đó.
    if request.reason_code not in allowed_reason_codes(request.category.value):
        raise _error("INVALID_REASON_CODE", status.HTTP_400_BAD_REQUEST)
    submitted = {
        "merchant_type": request.merchant_type,
        "service_delivered": request.service_delivered,
        "note": request.note.strip(),
    }
    if any(
        submitted.get(field) is None or submitted.get(field) == "" for field in required_fields(request.category.value)
    ):
        raise _error("MISSING_REFUND_CONTEXT", status.HTTP_400_BAD_REQUEST)

    transaction = db.get(Transaction, request.tx_id)
    # Do not disclose whether an unknown transaction exists.
    if transaction is None or transaction.owner_id != customer_id:
        raise _error("NOT_OWNER", status.HTTP_403_FORBIDDEN)
    created_at = transaction.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    if created_at < datetime.now(UTC) - timedelta(days=60):
        raise _error("OUT_OF_CLAIM_WINDOW", status.HTTP_422_UNPROCESSABLE_ENTITY)

    if request.category.value == "chuyen_nham":
        # Serialize submissions for the same original transfer on both databases.
        db.execute(update(Transaction).where(Transaction.tx_id == request.tx_id).values(status=Transaction.status))
    duplicate = db.scalar(
        select(Ticket.ticket_id).where(
            Ticket.customer_id == customer_id,
            Ticket.tx_id == request.tx_id,
            Ticket.category == request.category.value,
            Ticket.state.not_in(("CLOSED", "REJECTED", "EXECUTED")),
        )
    )
    if request.category.value == "chuyen_nham":
        existing = db.get(ReturnRequest, request.tx_id)
        if existing or duplicate:
            original = db.get(Ticket, existing.ticket_id if existing else duplicate)
            if original and original.customer_id == customer_id:
                return ComplaintCreateResponse(ticket_id=original.ticket_id, state=original.state)
    if duplicate is not None:
        raise _error("DUPLICATE_TICKET", status.HTTP_409_CONFLICT)

    now = datetime.now(UTC)
    manual_review = request.category.value == "other_problem" or request.reason_code in {
        "other",
        "khac",
        "manual_review",
    }
    account = TransactionRepository(db).get_account_by_customer_id(customer_id)
    # `otp_verified` và `account_id` phải nằm trong bản ghi SQL chứ không chỉ trong
    # bộ nhớ: sau khi tiến trình khởi động lại, ticket được dựng lại từ SQL và
    # engine cần đủ hai trường này để chạy lại điều tra.
    form_data = {
        "merchant_type": request.merchant_type,
        "service_delivered": request.service_delivered,
        "note": request.note,
        "attachment": request.attachment,
        "otp_verified": True,
        "account_id": account.account_id if account is not None else None,
    }
    # Đóng băng bản workflow ngay lúc tiếp nhận: quy trình xử lý là thứ của
    # thời điểm xử lý. Sửa rule sau đó không hồi tố lên ticket này (ADR-004).
    workflow_version_id = get_active_workflow().version_id
    ticket = Ticket(
        ticket_id=f"TCK-{uuid4().hex[:8].upper()}",
        customer_id=customer_id,
        tx_id=request.tx_id,
        category=request.category.value,
        reason_code=request.reason_code,
        form_data=form_data,
        classification="can_nhan_vien_xem_xet" if manual_review else None,
        state="PENDING_HUMAN_REVIEW" if manual_review else "NEW",
        workflow_version_id=workflow_version_id,
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.commit()
    ticket_repo.save_ticket(
        ticket.ticket_id,
        {
            "ticket_id": ticket.ticket_id,
            "customer_id": customer_id,
            "authenticated_user_id": customer_id,
            "account_id": account.account_id if account is not None else None,
            "tx_id": ticket.tx_id,
            "transaction_created_at": created_at.isoformat(),
            "category": ticket.category,
            "reason_code": ticket.reason_code,
            "form_data": form_data,
            "classification": ticket.classification,
            "state": ticket.state,
            "workflow_version_id": workflow_version_id,
            "activity_logs": [],
            "appeal_count": ticket.appeal_count,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        },
    )
    log_activity(
        ticket_id=ticket.ticket_id,
        actor=customer_id,
        action="CREATE_TICKET",
        input_data={
            "tx_id": ticket.tx_id,
            "category": ticket.category,
            "reason_code": ticket.reason_code,
        },
        output_summary="Ghi nhận ticket khiếu nại sau khi xác thực khách hàng",
    )
    created_complaints[ticket.ticket_id] = {
        "customer_id": customer_id,
        "request": request,
        "classification": ticket.classification,
        "state": ticket.state,
    }
    return ComplaintCreateResponse(ticket_id=ticket.ticket_id, state=ticket.state)
