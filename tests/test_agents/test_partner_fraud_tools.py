"""Acceptance tests for the partner-bank and deterministic fraud tools."""

import importlib
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker

from src.models.transaction import Transaction, TransactionStatus
from src.services.db import init_db, seed_database

fraud_module = importlib.import_module("src.agents.tools.check_fraud_signal")
partner_module = importlib.import_module("src.agents.tools.check_partner_bank_status")


class ActivityLogSpy:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def __call__(self, **event: object) -> dict[str, str]:
        self.events.append(event)
        return {"log_id": f"log-{len(self.events)}"}


@pytest.fixture
def tool_context(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'partner-fraud-test.db'}")
    init_db(engine)
    seed_database(engine)
    test_session_factory = sessionmaker(bind=engine)
    log_spy = ActivityLogSpy()

    monkeypatch.setattr(fraud_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(fraud_module, "log_activity", log_spy)
    monkeypatch.setattr(partner_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(partner_module, "log_activity", log_spy)

    return engine, log_spy


def _invoke_fraud(tx_id: str, authenticated_user_id: str = "cus_882") -> dict:
    return fraud_module.check_fraud_signal.invoke(
        {
            "tx_id": tx_id,
            "authenticated_user_id": authenticated_user_id,
        }
    )


def _invoke_partner(tx_id: str, authenticated_user_id: str = "cus_882") -> dict:
    return partner_module.check_partner_bank_status.invoke(
        {
            "tx_id": tx_id,
            "authenticated_user_id": authenticated_user_id,
        }
    )


def _add_transaction(
    engine,
    *,
    tx_id: str,
    amount: Decimal,
    counterparty_id: str | None,
) -> None:
    with engine.begin() as connection:
        connection.execute(
            insert(Transaction).values(
                tx_id=tx_id,
                owner_id="cus_882",
                counterparty_id=counterparty_id,
                status=TransactionStatus.SUCCESS,
                amount=amount,
                merchant_id=None,
                reference_code=None,
                money_deducted=True,
                created_at=datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
            )
        )


def test_tool_inputs_match_baseline_schema():
    assert set(partner_module.check_partner_bank_status.args) == {
        "tx_id",
        "authenticated_user_id",
    }
    assert set(fraud_module.check_fraud_signal.args) == {
        "tx_id",
        "authenticated_user_id",
    }


@pytest.mark.parametrize(
    ("tx_id", "expected"),
    [
        (
            "GD-PARTNER-ON-TIME",
            {
                "partner_status": "on_time",
                "eta_hours": 0,
                "partner_reference": "BANK-REF-ON-TIME",
            },
        ),
        (
            "GD-2002",
            {
                "partner_status": "delayed",
                "eta_hours": 6,
                "partner_reference": "BANK-REF-5521",
            },
        ),
        (
            "GD-PARTNER-FAILED",
            {
                "partner_status": "failed_at_partner",
                "eta_hours": None,
                "partner_reference": "BANK-REF-FAILED",
            },
        ),
    ],
)
def test_partner_bank_supports_all_statuses(tool_context, tx_id, expected):
    result = _invoke_partner(tx_id)

    assert result == expected


def test_partner_timeout_returns_contract_error(tool_context):
    result = _invoke_partner("GD-PARTNER-TIMEOUT")

    assert result == {
        "error_code": "PARTNER_TIMEOUT",
        "message": "Ngân hàng đối tác không phản hồi trong thời gian cho phép.",
    }


def test_partner_returns_not_found_before_calling_adapter(tool_context, monkeypatch):
    adapter = Mock()
    monkeypatch.setattr(partner_module, "partner_bank_service", adapter)

    result = _invoke_partner("GD-UNKNOWN")

    assert result == {
        "error_code": "TX_NOT_FOUND",
        "message": "Không tìm thấy giao dịch.",
    }
    adapter.check_status.assert_not_called()


def test_partner_rejects_cross_owner_before_calling_adapter(tool_context, monkeypatch):
    adapter = Mock()
    monkeypatch.setattr(partner_module, "partner_bank_service", adapter)

    result = _invoke_partner("GD-9999")

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert set(result) == {"error_code", "message"}
    assert "GD-9999" not in repr(result)
    assert "cus_777" not in repr(result)
    adapter.check_status.assert_not_called()


def test_fraud_returns_low_risk_for_normal_transaction(tool_context):
    assert _invoke_fraud("GD-1001") == {
        "fraud_flag": "none",
        "risk_score": "low",
        "reasons": [],
    }


def test_fraud_marks_high_value_transaction_as_suspected(tool_context):
    engine, _ = tool_context
    _add_transaction(
        engine,
        tx_id="GD-HIGH-VALUE",
        amount=Decimal("5000000"),
        counterparty_id="cus_910",
    )

    assert _invoke_fraud("GD-HIGH-VALUE") == {
        "fraud_flag": "suspected",
        "risk_score": "medium",
        "reasons": ["high_value_transaction"],
    }


def test_fraud_marks_blacklisted_counterparty_as_confirmed(tool_context):
    engine, _ = tool_context
    _add_transaction(
        engine,
        tx_id="GD-BLACKLISTED",
        amount=Decimal("100000"),
        counterparty_id="cus_999",
    )

    assert _invoke_fraud("GD-BLACKLISTED") == {
        "fraud_flag": "confirmed",
        "risk_score": "high",
        "reasons": ["counterparty_blacklisted"],
    }


def test_fraud_result_is_deterministic(tool_context):
    first = _invoke_fraud("GD-1001")
    second = _invoke_fraud("GD-1001")

    assert first == second


def test_fraud_rejects_cross_owner_without_leaking_transaction(tool_context):
    result = _invoke_fraud("GD-9999")

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert set(result) == {"error_code", "message"}
    assert "GD-9999" not in repr(result)
    assert "cus_777" not in repr(result)


def test_fraud_returns_not_found_error(tool_context):
    assert _invoke_fraud("GD-missing") == {
        "error_code": "TX_NOT_FOUND",
        "message": "Không tìm thấy giao dịch.",
    }
