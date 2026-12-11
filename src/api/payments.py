"""Merchant payments, including bounded demo fault injection."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.transactions import get_authenticated_user_id
from src.api.transfers import _error, _source
from src.config import get_settings
from src.models.transaction import Account, AccountType, Transaction, TransactionStatus
from src.models.transfer_intent import PaymentPosting, TransferIntent, TransferIntentStatus
from src.services.db import get_db
from src.services.ledger_service import SUSPENSE_ACCOUNT_ID, post_transfer

router = APIRouter(tags=["Payments"])
SCENARIOS = {"timeout_after_debit", "blocked_before_debit", "double_click", "hold_unreleased", "normal"}


class PaymentRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    merchant_id: str = Field(min_length=1)
    reference_code: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=0)
    scenario: str | None = None


class PaymentResponse(BaseModel):
    intent_id: str
    tx_id: str
    status: str
    money_deducted: bool
    transaction_ids: list[str] = Field(default_factory=list)


@router.post("/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment(
    request: PaymentRequest, user_id: str = Depends(get_authenticated_user_id), db: Session = Depends(get_db)
) -> PaymentResponse:
    scenario = request.scenario or "normal"
    if scenario not in SCENARIOS:
        raise _error("INVALID_SCENARIO", status.HTTP_422_UNPROCESSABLE_ENTITY)
    if request.scenario is not None and not get_settings().enable_fault_injection:
        raise _error("SCENARIO_NOT_ALLOWED", status.HTTP_403_FORBIDDEN)
    if db.scalar(select(TransferIntent).where(TransferIntent.idempotency_key == request.idempotency_key)):
        raise _error("DUPLICATE_INTENT", status.HTTP_409_CONFLICT)
    source = _source(db, user_id)
    merchant = db.get(Account, request.merchant_id)
    if merchant is None or merchant.type != AccountType.MERCHANT:
        raise _error("MERCHANT_NOT_FOUND", status.HTTP_404_NOT_FOUND)
    now = datetime.now(UTC)
    intent = TransferIntent(
        intent_id=f"TI-{uuid4().hex[:12].upper()}",
        owner_id=user_id,
        idempotency_key=request.idempotency_key,
        status=TransferIntentStatus.CREATED,
        created_at=now,
    )
    if scenario == "blocked_before_debit":
        tx_id = f"TX-{uuid4().hex[:12].upper()}"
        tx = Transaction(
            tx_id=tx_id,
            owner_id=user_id,
            counterparty_id=None,
            status=TransactionStatus.FAILED,
            amount=request.amount,
            merchant_id=merchant.account_id,
            reference_code=request.reference_code,
            money_deducted=False,
            is_simulated=True,
            created_at=now,
        )
        intent.status, intent.tx_id = TransferIntentStatus.REJECTED, tx_id
        # Chặn trước khi ghi nợ: không có chuyển động tiền nên không có bút toán.
        db.add_all([intent, tx])
        db.commit()
        return PaymentResponse(
            intent_id=intent.intent_id,
            tx_id=tx_id,
            status=tx.status.value,
            money_deducted=False,
            transaction_ids=[tx_id],
        )
    if source.balance < request.amount:
        raise _error("INSUFFICIENT_BALANCE", status.HTTP_422_UNPROCESSABLE_ENTITY)

    count = 2 if scenario in {"double_click", "hold_unreleased"} else 1
    total = request.amount * count
    if source.balance < total:
        raise _error("INSUFFICIENT_BALANCE", status.HTTP_422_UNPROCESSABLE_ENTITY)
    txs: list[Transaction] = []
    for index in range(count):
        tx_id = f"TX-{uuid4().hex[:12].upper()}"
        ref = (
            request.reference_code if scenario != "hold_unreleased" or index == 0 else f"HOLD-{request.reference_code}"
        )
        tx_status = TransactionStatus.FAILED if scenario == "timeout_after_debit" else TransactionStatus.SUCCESS
        txs.append(
            Transaction(
                tx_id=tx_id,
                owner_id=user_id,
                counterparty_id=None,
                status=tx_status,
                amount=request.amount,
                merchant_id=merchant.account_id,
                reference_code=ref,
                money_deducted=True,
                is_simulated=request.scenario is not None,
                created_at=now,
            )
        )
    intent.status, intent.tx_id = TransferIntentStatus.POSTED, txs[0].tx_id
    db.add_all([intent, *txs])
    db.flush()
    # Mỗi giao dịch một bút toán đối ứng. Hỏng sau khi ghi nợ thì tiền treo ở
    # suspense — đó cũng chính là nguồn tài trợ khi khách khiếu nại đúng ca này.
    credited_account_id = SUSPENSE_ACCOUNT_ID if scenario == "timeout_after_debit" else merchant.account_id
    for tx in txs:
        db.add(PaymentPosting(tx_id=tx.tx_id, intent_id=intent.intent_id))
        post_transfer(
            db,
            from_account_id=source.account_id,
            to_account_id=credited_account_id,
            amount=tx.amount,
            tx_id=tx.tx_id,
            created_at=now,
        )
    db.commit()
    return PaymentResponse(
        intent_id=intent.intent_id,
        tx_id=txs[0].tx_id,
        status=txs[0].status.value,
        money_deducted=True,
        transaction_ids=[tx.tx_id for tx in txs],
    )
