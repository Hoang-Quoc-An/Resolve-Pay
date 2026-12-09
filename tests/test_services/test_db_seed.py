"""Tests for database bootstrap and idempotent acceptance seed data."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Column, MetaData, String, Table, create_engine, func, inspect, select
from sqlalchemy.orm import Session

from src.models.transaction import Account, Transaction, TransactionStatus
from src.services.db import init_db, main, seed_database
from src.services.transaction_repository import TransactionRepository


@pytest.fixture
def database_engine(tmp_path):
    return create_engine(f"sqlite:///{tmp_path / 'seed-test.db'}")


def _snapshot_seed_data(database_engine):
    with Session(database_engine) as db:
        accounts = db.scalars(select(Account).order_by(Account.account_id)).all()
        transactions = db.scalars(select(Transaction).order_by(Transaction.tx_id)).all()
        return (
            [
                (account.account_id, account.customer_id, account.type, account.balance, account.status)
                for account in accounts
            ],
            [
                (
                    transaction.tx_id,
                    transaction.owner_id,
                    transaction.counterparty_id,
                    transaction.status,
                    transaction.amount,
                    transaction.merchant_id,
                    transaction.reference_code,
                    transaction.money_deducted,
                    transaction.created_at,
                )
                for transaction in transactions
            ],
        )


def test_init_db_uses_integrated_role1_and_role2_schema(database_engine):
    init_db(database_engine)

    inspector = inspect(database_engine)
    assert {
        "account",
        "auth_session",
        "customer",
        "ledger_entry",
        "ticket",
        "transaction",
    } <= set(inspector.get_table_names())
    assert {column["name"] for column in inspector.get_columns("account")} == {
        "account_id",
        "customer_id",
        "type",
        "balance",
        "status",
    }
    assert {column["name"] for column in inspector.get_columns("transaction")} == {
        "tx_id",
        "owner_id",
        "counterparty_id",
        "status",
        "amount",
        "merchant_id",
        "reference_code",
        "money_deducted",
        "created_at",
        "is_simulated",
        "partner_status",
        "partner_reference",
    }


def test_seed_contains_acceptance_scenarios(database_engine):
    init_db(database_engine)
    summary = seed_database(database_engine)

    # Đoạn hội thoại mẫu chỉ nạp khi bật cờ demo (`ENABLE_DEMO_FIXTURES`), và
    # `conftest` bật cờ đó cho toàn bộ bộ test.
    assert summary == {
        "accounts": 6,
        "transactions": 21,
        "opening_journals": 6,
        "conversations": 11,
        "conversation_messages": 57,
    }
    with Session(database_engine) as db:
        successful = db.get(Transaction, "GD-1001")
        processing = db.get(Transaction, "GD-2002")
        original = db.get(Transaction, "GD-3003")
        duplicate = db.get(Transaction, "GD-3004")
        pdpa_record = db.get(Transaction, "GD-9999")
        hold_source = db.get(Transaction, "GD-4001")
        hold = db.get(Transaction, "GD-4002-HOLD")
        external = db.get(Transaction, "GD-EXT-01")

        assert successful.status == TransactionStatus.SUCCESS
        assert successful.amount == Decimal("500000")
        assert processing.status == TransactionStatus.PROCESSING
        assert original.owner_id == "cus_882"
        assert original.status == TransactionStatus.SUCCESS
        assert original.amount == Decimal("3200000")
        assert duplicate.reference_code == original.reference_code == "DH-9981"
        assert duplicate.amount == original.amount
        assert (duplicate.created_at - original.created_at).total_seconds() == 8
        assert hold.amount == hold_source.amount
        assert hold.reference_code != hold_source.reference_code
        assert (hold.created_at - hold_source.created_at).total_seconds() <= 600
        assert pdpa_record.owner_id == "cus_777"
        assert external.merchant_id == "m_ext_01"


def test_seed_file_declares_full_scenario_coverage():
    seed_path = Path(__file__).resolve().parents[2] / "data" / "seed_transactions.json"
    payload = json.loads(seed_path.read_text(encoding="utf-8"))

    assert set(payload["scenario_coverage"]) == {f"S{number}" for number in range(1, 14)}
    transaction_ids = {transaction["tx_id"] for transaction in payload["transactions"]}
    declared_ids = {tx_id for scenario in payload["scenario_coverage"].values() for tx_id in scenario["tx_ids"]}
    assert declared_ids <= transaction_ids
    assert "GD-0000" not in transaction_ids


def test_seed_supports_s4_s11_and_external_merchant(database_engine):
    init_db(database_engine)
    seed_database(database_engine)

    with Session(database_engine) as db:
        s4_source = db.get(Transaction, "GD-4001")
        s11_source = db.get(Transaction, "GD-1101")
        s11_distractor = db.get(Transaction, "GD-1103-DISTRACTOR")
        repository = TransactionRepository(db)

        assert repository.find_duplicate_transaction(s4_source) is None
        assert repository.find_duplicate_transaction(s11_source).tx_id == "GD-1102-MATCH"
        assert s11_distractor.amount == s11_source.amount
        assert s11_distractor.reference_code != s11_source.reference_code

    registry_path = Path(__file__).resolve().parents[2] / "data" / "settlement_registry.yaml"
    registry = dict(
        line.split(": ", maxsplit=1) for line in registry_path.read_text(encoding="utf-8").splitlines() if line.strip()
    )
    assert registry == {"m_772": "internal", "m_ext_01": "merchant_third_party"}


def test_seed_is_idempotent(database_engine):
    init_db(database_engine)
    seed_database(database_engine)
    first_snapshot = _snapshot_seed_data(database_engine)

    seed_database(database_engine)
    second_snapshot = _snapshot_seed_data(database_engine)

    assert second_snapshot == first_snapshot
    with Session(database_engine) as db:
        # 6 tài khoản seed + acc_opening do bút toán mở sổ tạo ra.
        assert db.scalar(select(func.count()).select_from(Account)) == 7
        assert db.scalar(select(func.count()).select_from(Transaction)) == 21


def test_seed_populates_minimal_customer_compatibility_table(database_engine):
    metadata = MetaData()
    customer = Table("customer", metadata, Column("customer_id", String, primary_key=True))
    metadata.create_all(database_engine)
    init_db(database_engine)

    seed_database(database_engine)

    with database_engine.connect() as connection:
        assert connection.execute(select(customer.c.customer_id).order_by(customer.c.customer_id)).scalars().all() == [
            "cus_777",
            "cus_882",
            "cus_910",
        ]


def test_seed_command_bootstraps_database(database_engine, capsys):
    assert main(["--seed"], bind=database_engine) == 0
    assert main(["--seed"], bind=database_engine) == 0

    assert capsys.readouterr().out.count("6 accounts, 21 transactions") == 2
    with Session(database_engine) as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 21
