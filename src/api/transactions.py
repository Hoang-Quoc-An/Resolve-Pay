"""Customer-facing API for listing recent account transactions."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.middleware.pdpa_filter import guard_owner
from src.services.db import get_db
from src.services.logging_service import log_activity
from src.services.transaction_repository import TransactionRepository

DEFAULT_LIMIT = 10
MAX_LIMIT = 100
SESSION_ERROR = {
    "error_code": "SESSION_EXPIRED",
    "message": "Phiên xác thực không hợp lệ hoặc đã hết hạn.",
}

router = APIRouter(tags=["Transactions"])


class RecentTransactionItem(BaseModel):
    tx_id: str
    amount: int | float
    created_at: str
    status: str


class RecentTransactionsResponse(BaseModel):
    transactions: list[RecentTransactionItem]


def _session_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=dict(SESSION_ERROR),
    )


def _decode_role1_session(token: str) -> dict[str, Any]:
    """Delegate token verification to Role 1 when its auth service is available."""
    try:
        from src.services.auth_service import AuthService
    except ModuleNotFoundError as exc:
        raise _session_exception() from exc

    try:
        payload = AuthService.decode_session_token(token)
    except Exception as exc:
        raise _session_exception() from exc

    if not isinstance(payload, dict):
        raise _session_exception()
    return payload


def get_authenticated_user_id(
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Validate a Role 1 Bearer session and return its customer identity."""
    if authorization is None:
        raise _session_exception()

    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise _session_exception()

    try:
        payload = _decode_role1_session(token.strip())
    except Exception as exc:
        raise _session_exception() from exc
    authenticated_user_id = payload.get("authenticated_user_id") or payload.get("user_id") or payload.get("sub")
    if not isinstance(authenticated_user_id, str) or not authenticated_user_id:
        raise _session_exception()
    return authenticated_user_id


def _amount_as_number(amount: Decimal) -> int | float:
    return int(amount) if amount == amount.to_integral_value() else float(amount)


def _as_utc_iso8601(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@router.get(
    "/accounts/{account_id}/recent-transactions",
    response_model=RecentTransactionsResponse,
)
def get_recent_transactions(
    account_id: str,
    authenticated_user_id: Annotated[str, Depends(get_authenticated_user_id)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> RecentTransactionsResponse:
    """Return only the contracted fields for an authenticated owner's account."""
    repository = TransactionRepository(db, log_activity_hook=log_activity)
    account = repository.get_account_by_account_id(account_id)
    access_error = guard_owner(
        account.customer_id if account is not None else None,
        authenticated_user_id,
        log_activity_hook=log_activity,
    )
    if access_error is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=access_error,
        )

    transactions = repository.get_recent_transactions(authenticated_user_id, limit)
    return RecentTransactionsResponse(
        transactions=[
            RecentTransactionItem(
                tx_id=transaction.tx_id,
                amount=_amount_as_number(transaction.amount),
                created_at=_as_utc_iso8601(transaction.created_at),
                status=transaction.status.value,
            )
            for transaction in transactions
        ]
    )
