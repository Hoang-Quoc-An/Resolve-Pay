"""Load canonical Role 2 account and transaction fixtures from JSON."""

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from src.models.transaction import AccountStatus, AccountType, TransactionStatus

SEED_FILE: Final = Path(__file__).resolve().parents[2] / "data" / "seed_transactions.json"


def _load_seed_file() -> dict[str, Any]:
    with SEED_FILE.open(encoding="utf-8") as seed_file:
        return json.load(seed_file)


def _parse_account(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        **raw,
        "type": AccountType(raw["type"]),
        "balance": Decimal(str(raw["balance"])),
        "status": AccountStatus(raw["status"]),
    }


def _parse_transaction(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        **raw,
        "status": TransactionStatus(raw["status"]),
        "amount": Decimal(str(raw["amount"])),
        "created_at": datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00")),
    }


_SEED_PAYLOAD = _load_seed_file()

ACCOUNT_SEED_DATA: Final = tuple(_parse_account(account) for account in _SEED_PAYLOAD["accounts"])
TRANSACTION_SEED_DATA: Final = tuple(_parse_transaction(transaction) for transaction in _SEED_PAYLOAD["transactions"])
