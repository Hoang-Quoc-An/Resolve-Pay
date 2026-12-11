"""Tool: check_duplicate_transaction — Phát hiện giao dịch trùng lặp."""

from decimal import Decimal

from langchain_core.tools import tool
from sqlalchemy import select

from src.models.ledger import LedgerDirection, LedgerEntry
from src.models.transaction import Account, AccountType, Transaction
from src.models.transfer_intent import PaymentPosting

from src.middleware.pdpa_filter import guard_owner
from src.services.db import SessionLocal
from src.services.logging_service import log_activity
from src.services.settlement_registry import get_settlement_source
from src.services.transaction_repository import TransactionRepository

TX_NOT_FOUND_ERROR = {
    "error_code": "TX_NOT_FOUND",
    "message": "Không tìm thấy giao dịch.",
}


def _number(value: Decimal | float) -> int | float:
    """Keep whole VND amounts and second gaps as integers."""
    return int(value) if value == int(value) else float(value)


@tool
def check_duplicate_transaction(tx_id: str, authenticated_user_id: str) -> dict:
    """Verify two distinct wallet debits for one authenticated payment request."""
    with SessionLocal() as session:
        repository = TransactionRepository(session, log_activity_hook=log_activity)
        transaction = repository.get_transaction_by_tx_id(tx_id)
        if transaction is None:
            return dict(TX_NOT_FOUND_ERROR)

        access_error = guard_owner(
            transaction.owner_id,
            authenticated_user_id,
            log_activity_hook=log_activity,
        )
        if access_error is not None:
            return access_error

        intent_id = session.scalar(select(PaymentPosting.intent_id).where(PaymentPosting.tx_id == tx_id))
        postings = (
            session.scalars(select(Transaction).join(PaymentPosting).where(PaymentPosting.intent_id == intent_id)).all()
            if intent_id
            else []
        )
        peers = [
            tx
            for tx in postings
            if tx.tx_id != tx_id
            and tx.owner_id == transaction.owner_id
            and tx.merchant_id == transaction.merchant_id
            and tx.amount == transaction.amount
            and tx.reference_code == transaction.reference_code
        ]
        entries = session.execute(
            select(LedgerEntry, Account)
            .join(Account)
            .where(
                LedgerEntry.tx_id.in_([tx.tx_id for tx in postings]),
                Account.customer_id == authenticated_user_id,
                Account.type == AccountType.PERSONAL,
            )
        ).all()
        debits = [
            entry
            for entry, account in entries
            if entry.direction == LedgerDirection.DEBIT and entry.amount == transaction.amount
        ]
        if (
            len(postings) != 2
            or len(peers) != 1
            or len(entries) != 2
            or len(debits) != 2
            or len({e.tx_id for e in debits}) != 2
            or len({e.account_id for e in debits}) != 1
            or len({e.journal_id for e in debits}) != 2
        ):
            return {
                "duplicate_confirmed": False,
                "matched_tx_id": None,
                "duplicate_amount": 0,
                "source": None,
            }

        matched_transaction = peers[0]
        matched_access_error = guard_owner(
            matched_transaction.owner_id,
            authenticated_user_id,
            log_activity_hook=log_activity,
        )
        if matched_access_error is not None:
            return matched_access_error

        time_gap_seconds = abs((matched_transaction.created_at - transaction.created_at).total_seconds())
        return {
            "duplicate_confirmed": True,
            "matched_tx_id": matched_transaction.tx_id,
            "duplicate_amount": _number(matched_transaction.amount),
            "source": get_settlement_source(transaction.merchant_id),
            "time_gap_seconds": _number(time_gap_seconds),
        }
