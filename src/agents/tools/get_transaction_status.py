"""Tool: get_transaction_status — Tra cứu trạng thái giao dịch."""

from datetime import UTC, datetime
from decimal import Decimal

from langchain_core.tools import tool

from src.middleware.pdpa_filter import guard_owner
from src.services.db import SessionLocal
from src.services.logging_service import log_activity
from src.services.transaction_repository import TransactionRepository

TX_NOT_FOUND_ERROR = {
    "error_code": "TX_NOT_FOUND",
    "message": "Không tìm thấy giao dịch.",
}


def _amount_as_number(amount: Decimal) -> int | float:
    return int(amount) if amount == amount.to_integral_value() else float(amount)


def _as_utc_iso8601(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@tool
def get_transaction_status(tx_id: str, authenticated_user_id: str) -> dict:
    """Tra cứu trạng thái hiện tại của một giao dịch thuộc khách hàng đã xác thực.

    Args:
        tx_id: Mã giao dịch cần tra cứu.
        authenticated_user_id: ID khách hàng lấy từ phiên xác thực.

    Returns:
        Thông tin trạng thái giao dịch hoặc lỗi TX_NOT_FOUND/NOT_OWNER.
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

        return {
            "tx_id": transaction.tx_id,
            "status": transaction.status.value,
            "amount": _amount_as_number(transaction.amount),
            "currency": "VND",
            "owner_id": transaction.owner_id,
            "counterparty_id": transaction.counterparty_id,
            "merchant_id": transaction.merchant_id,
            "reference_code": transaction.reference_code,
            "money_deducted": transaction.money_deducted,
            "created_at": _as_utc_iso8601(transaction.created_at),
        }
