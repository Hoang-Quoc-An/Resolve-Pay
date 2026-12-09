"""Tool: check_partner_bank_status — Đối soát ngân hàng đối tác giả lập."""

from datetime import UTC, datetime
from hashlib import sha256

from langchain_core.tools import tool

from src.middleware.pdpa_filter import guard_owner
from src.services.db import SessionLocal
from src.services.logging_service import log_activity
from src.services.partner_bank_service import (
    PartnerBankTimeoutError,
    partner_bank_service,
)
from src.services.transaction_repository import TransactionRepository

TX_NOT_FOUND_ERROR = {
    "error_code": "TX_NOT_FOUND",
    "message": "Không tìm thấy giao dịch.",
}

PARTNER_TIMEOUT_ERROR = {
    "error_code": "PARTNER_TIMEOUT",
    "message": "Ngân hàng đối tác không phản hồi trong thời gian cho phép.",
}


def _log_result(tx_id: str, output_summary: str) -> None:
    log_activity(
        ticket_id=None,
        actor="SYSTEM",
        action="tool.check_partner_bank_status",
        input_hash=sha256(tx_id.encode("utf-8")).hexdigest(),
        output_summary=output_summary,
        timestamp=datetime.now(UTC).isoformat(),
    )


@tool
def check_partner_bank_status(tx_id: str, authenticated_user_id: str) -> dict:
    """Đối soát trạng thái giao dịch chính chủ qua adapter ngân hàng giả lập.

    Args:
        tx_id: Mã giao dịch cần đối soát.
        authenticated_user_id: ID khách hàng lấy từ phiên xác thực.

    Returns:
        Trạng thái đối tác hoặc lỗi TX_NOT_FOUND/NOT_OWNER/PARTNER_TIMEOUT.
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

    try:
        result = partner_bank_service.check_status(tx_id)
    except PartnerBankTimeoutError:
        _log_result(tx_id, "error_code=PARTNER_TIMEOUT")
        return dict(PARTNER_TIMEOUT_ERROR)

    _log_result(tx_id, f"partner_status={result['partner_status']}")
    return result
