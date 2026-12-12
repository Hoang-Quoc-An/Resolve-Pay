"""P2P transfer creation.  Intent idempotency is deliberately separate from refunds."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.transactions import get_authenticated_user_id
from src.config import get_settings
from src.models.customer import Customer
from src.models.transaction import Account, AccountStatus, AccountType, Transaction, TransactionStatus
from src.models.transfer_intent import TransferIntent, TransferIntentStatus
from src.services.db import get_db
from src.services.ledger_service import SUSPENSE_ACCOUNT_ID, post_transfer
from src.services.partner_bank_service import partner_bank_service

router = APIRouter(tags=["Transfers"])

PARTNER_SCENARIOS = {"partner_delayed", "partner_failed", "partner_on_time", "partner_success"}
SCENARIOS = PARTNER_SCENARIOS | {"normal"}


class TransferRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    recipient: str = Field(min_length=1, max_length=100, description="Phone number or linked_wallet")
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=0)
    scenario: str | None = None


class TransferResponse(BaseModel):
    intent_id: str
    tx_id: str
    status: str
    money_deducted: bool


def _error(code: str, http_status: int) -> HTTPException:
    return HTTPException(http_status, detail={"error_code": code, "message": code})


def _source(db: Session, user_id: str) -> Account:
    account = db.scalar(select(Account).where(Account.customer_id == user_id, Account.type == AccountType.PERSONAL))
    if account is None:
        raise _error("NOT_OWNER", status.HTTP_403_FORBIDDEN)
    if account.status == AccountStatus.LOCKED:
        raise _error("ACCOUNT_LOCKED", status.HTTP_423_LOCKED)
    return account


def _existing(db: Session, key: str) -> TransferResponse | None:
    intent = db.scalar(select(TransferIntent).where(TransferIntent.idempotency_key == key))
    if intent is None:
        return None
    # A repeated key is never allowed to create a second movement.
    raise _error("DUPLICATE_INTENT", status.HTTP_409_CONFLICT)


@router.post("/transfers", response_model=TransferResponse, status_code=status.HTTP_201_CREATED)
def create_transfer(
    request: TransferRequest, user_id: str = Depends(get_authenticated_user_id), db: Session = Depends(get_db)
) -> TransferResponse:
    scenario = request.scenario or "normal"
    if scenario not in SCENARIOS or (scenario == "partner_success" and request.recipient != "linked_wallet"):
        raise _error("INVALID_SCENARIO", status.HTTP_422_UNPROCESSABLE_ENTITY)
    if request.scenario is not None and not get_settings().enable_fault_injection:
        raise _error("SCENARIO_NOT_ALLOWED", status.HTTP_403_FORBIDDEN)
    _existing(db, request.idempotency_key)
    source = _source(db, user_id)
    if source.balance < request.amount:
        raise _error("INSUFFICIENT_BALANCE", status.HTTP_422_UNPROCESSABLE_ENTITY)

    recipient_customer = (
        None
        if request.recipient == "linked_wallet"
        else db.scalar(select(Customer).where(Customer.phone_number == request.recipient))
    )
    if request.recipient != "linked_wallet" and recipient_customer is None:
        raise _error("RECIPIENT_NOT_FOUND", status.HTTP_404_NOT_FOUND)
    if recipient_customer is not None and recipient_customer.customer_id == user_id:
        raise _error("INVALID_RECIPIENT", status.HTTP_422_UNPROCESSABLE_ENTITY)

    now = datetime.now(UTC)
    tx_id = f"TX-{uuid4().hex[:12].upper()}"
    intent = TransferIntent(
        intent_id=f"TI-{uuid4().hex[:12].upper()}",
        owner_id=user_id,
        idempotency_key=request.idempotency_key,
        status=TransferIntentStatus.CREATED,
        created_at=now,
    )
    partner_status = partner_reference = None
    tx_status = TransactionStatus.SUCCESS
    if recipient_customer is None:
        # The adapter remains the contract boundary; scenario only selects its documented result.
        partner_status = {
            "partner_delayed": "delayed",
            "partner_failed": "failed_at_partner",
            "partner_on_time": "on_time",
        }.get(scenario, "on_time")
        partner_reference = partner_bank_service.check_status(tx_id)["partner_reference"]
        tx_status = TransactionStatus.SUCCESS if scenario == "partner_success" else TransactionStatus.PROCESSING
        # Tiền rời ví khách nhưng chưa tới đích thì treo ở suspense, không bốc hơi.
        credited_account_id = SUSPENSE_ACCOUNT_ID
    else:
        destination = db.scalar(
            select(Account).where(
                Account.customer_id == recipient_customer.customer_id, Account.type == AccountType.PERSONAL
            )
        )
        if destination is None:
            raise _error("RECIPIENT_NOT_FOUND", status.HTTP_404_NOT_FOUND)
        credited_account_id = destination.account_id
    tx = Transaction(
        tx_id=tx_id,
        owner_id=user_id,
        counterparty_id=recipient_customer.customer_id if recipient_customer else None,
        status=tx_status,
        amount=request.amount,
        merchant_id=None,
        reference_code=None,
        money_deducted=True,
        is_simulated=request.scenario is not None,
        partner_status=partner_status,
        partner_reference=partner_reference,
        created_at=now,
    )
    intent.status, intent.tx_id = TransferIntentStatus.POSTED, tx_id
    db.add_all([intent, tx])
    db.flush()
    # Chuyển tiền qua sổ cái thay vì cộng trừ thẳng `balance`: một lần ghi thiếu
    # vế đối ứng làm tiền biến mất mà không có cách nào phát hiện (ADR-005).
    post_transfer(
        db,
        from_account_id=source.account_id,
        to_account_id=credited_account_id,
        amount=request.amount,
        tx_id=tx_id,
        created_at=now,
    )
    db.commit()
    return TransferResponse(intent_id=intent.intent_id, tx_id=tx_id, status=tx.status.value, money_deducted=True)
