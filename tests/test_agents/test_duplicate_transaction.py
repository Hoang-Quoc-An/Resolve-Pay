"""Acceptance tests for the duplicate transaction detection tool."""

import importlib
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker

from src.models.transaction import Transaction, TransactionStatus
from src.services.db import init_db, seed_database

duplicate_module = importlib.import_module("src.agents.tools.check_duplicate_transaction")


class ActivityLogSpy:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def __call__(self, **event: object) -> dict[str, str]:
        self.events.append(event)
        return {"log_id": f"log-{len(self.events)}"}


@pytest.fixture
def tool_context(tmp_path, monkeypatch, seed_duplicate_evidence):
    engine = create_engine(f"sqlite:///{tmp_path / 'duplicate-tool-test.db'}")
    init_db(engine)
    seed_database(engine)
    seed_duplicate_evidence(engine)
    test_session_factory = sessionmaker(bind=engine)
    log_spy = ActivityLogSpy()

    monkeypatch.setattr(duplicate_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(duplicate_module, "log_activity", log_spy)

    return engine, log_spy


def _invoke(tx_id: str, authenticated_user_id: str = "cus_882") -> dict:
    return duplicate_module.check_duplicate_transaction.invoke(
        {
            "tx_id": tx_id,
            "authenticated_user_id": authenticated_user_id,
        }
    )


def test_tool_inputs_match_baseline_schema():
    assert set(duplicate_module.check_duplicate_transaction.args) == {
        "tx_id",
        "authenticated_user_id",
    }


def test_check_duplicate_transaction_returns_acceptance_result(tool_context):
    _, log_spy = tool_context

    result = _invoke("GD-3003")

    assert result == {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-3004",
        "duplicate_amount": 3200000,
        "source": "internal",
        "time_gap_seconds": 8,
    }
    assert log_spy.events


def test_check_duplicate_transaction_does_not_match_itself(tool_context):
    result = _invoke("GD-1001")

    assert result == {
        "duplicate_confirmed": False,
        "matched_tx_id": None,
        "duplicate_amount": 0,
        "source": None,
    }


def test_check_duplicate_transaction_rejects_unreleased_hold_with_different_reference(tool_context):
    result = _invoke("GD-4001")

    assert result == {
        "duplicate_confirmed": False,
        "matched_tx_id": None,
        "duplicate_amount": 0,
        "source": None,
    }


def test_check_duplicate_transaction_ignores_same_amount_distractor(tool_context):
    result = _invoke("GD-1101")

    assert result == {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-1102-MATCH",
        "duplicate_amount": 990000,
        "source": "internal",
        "time_gap_seconds": 240,
    }


def test_check_duplicate_transaction_resolves_third_party_source_from_registry(tool_context):
    result = _invoke("GD-EXT-01")

    assert result == {
        "duplicate_confirmed": True,
        "matched_tx_id": "GD-EXT-02",
        "duplicate_amount": 420000,
        "source": "merchant_third_party",
        "time_gap_seconds": 12,
    }


def test_check_duplicate_transaction_ignores_unlinked_nearer_match(tool_context):
    engine, _ = tool_context
    with engine.begin() as connection:
        connection.execute(
            insert(Transaction).values(
                tx_id="GD-3005",
                owner_id="cus_882",
                counterparty_id=None,
                status=TransactionStatus.SUCCESS,
                amount=Decimal("3200000"),
                merchant_id="m_772",
                reference_code="DH-9981",
                money_deducted=True,
                created_at=datetime(2026, 12, 5, 9, 0, 3, tzinfo=UTC),
            )
        )

    result = _invoke("GD-3003")

    assert result["matched_tx_id"] == "GD-3004"
    assert result["time_gap_seconds"] == 8


def test_check_duplicate_transaction_rejects_cross_owner_without_leaking_match(tool_context):
    _, log_spy = tool_context

    result = _invoke("GD-9999")

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert set(result) == {"error_code", "message"}
    assert "GD-9999" not in repr(result)
    assert "cus_777" not in repr(result)
    logged_content = repr(log_spy.events)
    assert "GD-9999" not in logged_content
    assert "cus_777" not in logged_content


def test_check_duplicate_transaction_checks_matched_owner_before_returning(tool_context, monkeypatch):
    owner_checks: list[tuple[str | None, str]] = []
    real_guard_owner = duplicate_module.guard_owner

    def guard_owner_spy(owner_id, authenticated_user_id, **kwargs):
        owner_checks.append((owner_id, authenticated_user_id))
        return real_guard_owner(owner_id, authenticated_user_id, **kwargs)

    monkeypatch.setattr(duplicate_module, "guard_owner", guard_owner_spy)

    result = _invoke("GD-3003")

    assert result["matched_tx_id"] == "GD-3004"
    assert owner_checks == [
        ("cus_882", "cus_882"),
        ("cus_882", "cus_882"),
    ]


def test_check_duplicate_transaction_returns_not_found_error(tool_context):
    result = _invoke("GD-missing")

    assert result == {
        "error_code": "TX_NOT_FOUND",
        "message": "Không tìm thấy giao dịch.",
    }


@pytest.mark.parametrize("merchant", ["m_772", "m_ext_01"])
def test_payment_request_controls_duplicate_evidence(tool_context, monkeypatch, merchant):
    from types import SimpleNamespace
    from src.api import payments

    monkeypatch.setattr(payments, "get_settings", lambda: SimpleNamespace(enable_fault_injection=True))
    with sessionmaker(bind=tool_context[0])() as db:

        def pay(key, scenario):
            request = payments.PaymentRequest(
                idempotency_key=key, amount=100000, merchant_id=merchant, reference_code="same-order", scenario=scenario
            )
            return payments.create_payment(request, "cus_882", db)

        first = pay("normal-001", "normal")
        second = pay("normal-002", "normal")
        double = pay("double-001", "double_click")
        assert not _invoke(first.tx_id)["duplicate_confirmed"]
        assert not _invoke(second.tx_id)["duplicate_confirmed"]
        for tx_id in double.transaction_ids:
            result = _invoke(tx_id)
            assert result["duplicate_confirmed"]
            assert result["duplicate_amount"] == 100000
