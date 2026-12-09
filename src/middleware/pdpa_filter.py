"""PDPA owner guard shared by transaction and account read tools."""

from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

ActivityLogHook = Callable[..., Any]

NOT_OWNER_ERROR_CODE = "NOT_OWNER"
NOT_OWNER_MESSAGE = "Bạn không có quyền truy cập dữ liệu này."


def _access_input_hash(owner_id: str | None, authenticated_user_id: str) -> str:
    payload = f"{owner_id}\x1f{authenticated_user_id}"
    return sha256(payload.encode("utf-8")).hexdigest()


def guard_owner(
    owner_id: str | None,
    authenticated_user_id: str,
    *,
    log_activity_hook: ActivityLogHook | None = None,
) -> dict[str, str] | None:
    """Return a field-safe NOT_OWNER error when an authenticated owner does not match."""
    if owner_id == authenticated_user_id:
        return None

    if log_activity_hook is not None:
        log_activity_hook(
            ticket_id=None,
            actor="SYSTEM",
            action="pdpa_access_denied",
            input_hash=_access_input_hash(owner_id, authenticated_user_id),
            output_summary="access_denied",
            timestamp=datetime.now(UTC).isoformat(),
        )

    return {
        "error_code": NOT_OWNER_ERROR_CODE,
        "message": NOT_OWNER_MESSAGE,
    }
