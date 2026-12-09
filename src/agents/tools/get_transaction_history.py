"""Tool: get_transaction_history — Lấy lịch sử giao dịch theo khoảng thời gian."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from langchain_core.tools import tool

from src.middleware.pdpa_filter import guard_owner
from src.services.db import SessionLocal
from src.services.logging_service import log_activity
from src.services.transaction_repository import TransactionRepository

MAX_TIME_RANGE = timedelta(hours=24)
INVALID_TIME_RANGE_MESSAGE = "Khoảng thời gian phải hợp lệ và không vượt quá 24 giờ."


def _amount_as_number(amount: Decimal) -> int | float:
    return int(amount) if amount == amount.to_integral_value() else float(amount)


def _as_utc_iso8601(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso8601(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("time range value must be a string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _invalid_time_range_error(time_range: dict[str, str]) -> dict[str, str]:
    input_hash = sha256(repr(sorted(time_range.items())).encode("utf-8")).hexdigest()
    log_activity(
        ticket_id=None,
        actor="SYSTEM",
        action="tool.get_transaction_history.invalid_time_range",
        input_hash=input_hash,
        output_summary="error_code=INVALID_TIME_RANGE",
        timestamp=datetime.now(UTC).isoformat(),
    )
    return {
        "error_code": "INVALID_TIME_RANGE",
        "message": INVALID_TIME_RANGE_MESSAGE,
    }


@tool
def get_transaction_history(
    account_id: str,
    time_range: dict[str, str],
    authenticated_user_id: str,
) -> dict:
    """Lấy lịch sử giao dịch của tài khoản trong khoảng thời gian tối đa 24 giờ.

    Args:
        account_id: Mã tài khoản cần tra cứu.
        time_range: Khoảng ISO8601 gồm hai khóa ``from`` và ``to``.
        authenticated_user_id: ID khách hàng lấy từ phiên xác thực.

    Returns:
        Danh sách giao dịch hoặc lỗi INVALID_TIME_RANGE/NOT_OWNER.
    """
    try:
        start_at = _parse_iso8601(time_range["from"])
        end_at = _parse_iso8601(time_range["to"])
    except (KeyError, TypeError, ValueError):
        return _invalid_time_range_error(time_range)

    duration = end_at - start_at
    if duration < timedelta(0) or duration > MAX_TIME_RANGE:
        return _invalid_time_range_error(time_range)

    with SessionLocal() as session:
        repository = TransactionRepository(session, log_activity_hook=log_activity)
        account = repository.get_account_by_account_id(account_id)
        access_error = guard_owner(
            account.customer_id if account is not None else None,
            authenticated_user_id,
            log_activity_hook=log_activity,
        )
        if access_error is not None:
            return access_error

        transactions = repository.get_transaction_history(
            authenticated_user_id,
            start_at,
            end_at,
        )
        return {
            "transactions": [
                {
                    "tx_id": transaction.tx_id,
                    "amount": _amount_as_number(transaction.amount),
                    "merchant_id": transaction.merchant_id,
                    "reference_code": transaction.reference_code,
                    "created_at": _as_utc_iso8601(transaction.created_at),
                }
                for transaction in transactions
            ]
        }
