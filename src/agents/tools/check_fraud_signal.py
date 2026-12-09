"""Tool: check_fraud_signal — Đánh giá tín hiệu gian lận theo luật MVP."""

from decimal import Decimal

from langchain_core.tools import tool

from src.middleware.pdpa_filter import guard_owner
from src.models.transaction import Transaction
from src.services.db import SessionLocal
from src.services.logging_service import log_activity
from src.services.transaction_repository import TransactionRepository

TX_NOT_FOUND_ERROR = {
    "error_code": "TX_NOT_FOUND",
    "message": "Không tìm thấy giao dịch.",
}

BLACKLISTED_COUNTERPARTY_IDS = frozenset({"cus_999"})
HIGH_VALUE_THRESHOLD = Decimal("5000000")


def _evaluate_fraud_signal(transaction: Transaction) -> dict:
    """Apply ordered deterministic MVP rules to one transaction."""
    if transaction.counterparty_id in BLACKLISTED_COUNTERPARTY_IDS:
        return {
            "fraud_flag": "confirmed",
            "risk_score": "high",
            "reasons": ["counterparty_blacklisted"],
        }

    if transaction.amount >= HIGH_VALUE_THRESHOLD:
        return {
            "fraud_flag": "suspected",
            "risk_score": "medium",
            "reasons": ["high_value_transaction"],
        }

    return {
        "fraud_flag": "none",
        "risk_score": "low",
        "reasons": [],
    }


@tool
def check_fraud_signal(tx_id: str, authenticated_user_id: str) -> dict:
    """Đánh giá gian lận của một giao dịch thuộc khách hàng đã xác thực.

    Args:
        tx_id: Mã giao dịch cần đánh giá.
        authenticated_user_id: ID khách hàng lấy từ phiên xác thực.

    Returns:
        fraud_flag, risk_score và reasons hoặc lỗi TX_NOT_FOUND/NOT_OWNER.
    """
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

        return _evaluate_fraud_signal(transaction)
