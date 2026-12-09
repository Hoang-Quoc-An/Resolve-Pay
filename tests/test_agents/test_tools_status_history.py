"""Acceptance tests for transaction status and history tools."""

import importlib

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.services.db import init_db, seed_database

history_module = importlib.import_module("src.agents.tools.get_transaction_history")
status_module = importlib.import_module("src.agents.tools.get_transaction_status")


class ActivityLogSpy:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def __call__(self, **event: object) -> dict[str, str]:
        self.events.append(event)
        return {"log_id": f"log-{len(self.events)}"}


def test_tool_inputs_match_baseline_schema():
    assert set(status_module.get_transaction_status.args) == {"tx_id", "authenticated_user_id"}
    assert set(history_module.get_transaction_history.args) == {
        "account_id",
        "time_range",
        "authenticated_user_id",
    }


@pytest.fixture
def tool_context(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'tools-test.db'}")
    init_db(engine)
    seed_database(engine)
    test_session_factory = sessionmaker(bind=engine)
    log_spy = ActivityLogSpy()

    for module in (status_module, history_module):
        monkeypatch.setattr(module, "SessionLocal", test_session_factory)
        monkeypatch.setattr(module, "log_activity", log_spy)

    return log_spy


def test_get_transaction_status_returns_owned_transaction(tool_context):
    result = status_module.get_transaction_status.invoke(
        {
            "tx_id": "GD-3003",
            "authenticated_user_id": "cus_882",
        }
    )

    assert result == {
        "tx_id": "GD-3003",
        "status": "SUCCESS",
        "amount": 3200000,
        "currency": "VND",
        "owner_id": "cus_882",
        "counterparty_id": None,
        "merchant_id": "m_772",
        "reference_code": "DH-9981",
        "money_deducted": True,
        "created_at": "2026-12-05T09:00:00Z",
    }
    assert tool_context.events


def test_get_transaction_status_rejects_cross_owner_without_leaking_fields(tool_context):
    result = status_module.get_transaction_status.invoke(
        {
            "tx_id": "GD-9999",
            "authenticated_user_id": "cus_882",
        }
    )

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert set(result) == {"error_code", "message"}
    assert "GD-9999" not in repr(result)
    assert "cus_777" not in repr(result)
    assert tool_context.events
    logged_content = repr(tool_context.events)
    assert "GD-9999" not in logged_content
    assert "cus_777" not in logged_content


def test_get_transaction_status_returns_not_found_error_and_logs(tool_context):
    result = status_module.get_transaction_status.invoke(
        {
            "tx_id": "GD-missing",
            "authenticated_user_id": "cus_882",
        }
    )

    assert result == {
        "error_code": "TX_NOT_FOUND",
        "message": "Không tìm thấy giao dịch.",
    }
    assert tool_context.events


def test_get_transaction_history_returns_owned_transactions(tool_context):
    result = history_module.get_transaction_history.invoke(
        {
            "account_id": "acc_882",
            "time_range": {
                "from": "2026-12-05T08:59:00Z",
                "to": "2026-12-05T09:01:00Z",
            },
            "authenticated_user_id": "cus_882",
        }
    )

    assert result == {
        "transactions": [
            {
                "tx_id": "GD-3003",
                "amount": 3200000,
                "merchant_id": "m_772",
                "reference_code": "DH-9981",
                "created_at": "2026-12-05T09:00:00Z",
            },
            {
                "tx_id": "GD-3004",
                "amount": 3200000,
                "merchant_id": "m_772",
                "reference_code": "DH-9981",
                "created_at": "2026-12-05T09:00:08Z",
            },
        ]
    }
    assert tool_context.events


def test_get_transaction_history_rejects_cross_owner(tool_context):
    result = history_module.get_transaction_history.invoke(
        {
            "account_id": "acc_777",
            "time_range": {
                "from": "2026-12-05T00:00:00Z",
                "to": "2026-12-06T00:00:00Z",
            },
            "authenticated_user_id": "cus_882",
        }
    )

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert set(result) == {"error_code", "message"}


def test_get_transaction_history_rejects_range_over_24_hours_and_logs(tool_context):
    result = history_module.get_transaction_history.invoke(
        {
            "account_id": "acc_882",
            "time_range": {
                "from": "2026-12-05T00:00:00Z",
                "to": "2026-12-06T00:00:01Z",
            },
            "authenticated_user_id": "cus_882",
        }
    )

    assert result == {
        "error_code": "INVALID_TIME_RANGE",
        "message": "Khoảng thời gian phải hợp lệ và không vượt quá 24 giờ.",
    }
    assert tool_context.events[-1]["action"] == "tool.get_transaction_history.invalid_time_range"


def test_get_transaction_history_allows_exactly_24_hours(tool_context):
    result = history_module.get_transaction_history.invoke(
        {
            "account_id": "acc_882",
            "time_range": {
                "from": "2026-12-05T00:00:00Z",
                "to": "2026-12-06T00:00:00Z",
            },
            "authenticated_user_id": "cus_882",
        }
    )

    assert "transactions" in result
