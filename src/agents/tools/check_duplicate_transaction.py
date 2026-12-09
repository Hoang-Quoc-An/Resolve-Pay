"""Tool: check_duplicate_transaction — Phát hiện giao dịch trùng lặp."""

from decimal import Decimal

from langchain_core.tools import tool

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
    """Kiểm tra một giao dịch có trùng với giao dịch gần nhất hay không.

    Hai giao dịch được xem là trùng khi khác mã giao dịch, cùng chủ sở hữu,
    cùng mã tham chiếu, cùng số tiền, cùng merchant và nằm trong cửa sổ thời
    gian cho phép. Nguồn xử lý được tra từ settlement registry của merchant.

    Args:
        tx_id: Mã giao dịch cần kiểm tra.
        authenticated_user_id: ID khách hàng lấy từ phiên xác thực.

    Returns:
        Kết quả đối chiếu hoặc lỗi TX_NOT_FOUND/NOT_OWNER.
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

        matched_transaction = repository.find_duplicate_transaction(transaction)
        if matched_transaction is None:
            return {
                "duplicate_confirmed": False,
                "matched_tx_id": None,
                "duplicate_amount": 0,
                "source": None,
            }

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
