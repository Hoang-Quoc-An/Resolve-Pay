"""Tests for shared transaction queries and the PDPA owner guard."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from src.middleware.pdpa_filter import guard_owner
from src.models.transaction import AccountType, Transaction, TransactionStatus
from src.services.db import init_db, seed_database
from src.services.transaction_repository import TransactionRepository


class ActivityLogSpy:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def __call__(self, **event: object) -> None:
        self.events.append(event)


@pytest.fixture
def database_engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'repository-test.db'}")
    init_db(engine)
    seed_database(engine)
    return engine


@pytest.fixture
def repository(database_engine):
    with Session(database_engine) as session:
        yield TransactionRepository(session)


def test_get_transaction_by_tx_id(repository):
    transaction = repository.get_transaction_by_tx_id("GD-3003")

    assert transaction is not None
    assert transaction.tx_id == "GD-3003"
    assert transaction.owner_id == "cus_882"


def test_get_transaction_by_tx_id_returns_none_when_missing(repository):
    assert repository.get_transaction_by_tx_id("GD-DOES-NOT-EXIST") is None


def test_get_account_by_account_id(repository):
    account = repository.get_account_by_account_id("m_772")

    assert account is not None
    assert account.account_id == "m_772"
    assert account.type == AccountType.MERCHANT


def test_get_account_by_account_id_returns_none_when_missing(repository):
    assert repository.get_account_by_account_id("acc_does_not_exist") is None


def test_get_transaction_history_filters_owner_and_time_range(repository):
    transactions = repository.get_transaction_history(
        "cus_882",
        datetime(2026, 12, 5, 8, 59, tzinfo=UTC),
        datetime(2026, 12, 5, 9, 1, tzinfo=UTC),
    )

    assert [transaction.tx_id for transaction in transactions] == ["GD-3003", "GD-3004"]
    assert all(transaction.owner_id == "cus_882" for transaction in transactions)


def test_get_transaction_history_rejects_reversed_time_range(repository):
    with pytest.raises(ValueError, match="start_at"):
        repository.get_transaction_history(
            "cus_882",
            datetime(2026, 12, 6, tzinfo=UTC),
            datetime(2026, 12, 5, tzinfo=UTC),
        )


def test_get_recent_transactions_returns_newest_first_and_honors_limit(repository):
    transactions = repository.get_recent_transactions("cus_882", 2)

    assert [transaction.tx_id for transaction in transactions] == ["GD-2002", "GD-1001"]


def test_get_recent_transactions_rejects_non_positive_limit(repository):
    with pytest.raises(ValueError, match="limit"):
        repository.get_recent_transactions("cus_882", 0)


def test_find_duplicate_transaction_returns_nearest_match(database_engine):
    with database_engine.begin() as connection:
        connection.execute(
            insert(Transaction).values(
                tx_id="GD-3005-NEAREST",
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

    with Session(database_engine) as session:
        repository = TransactionRepository(session)
        source = repository.get_transaction_by_tx_id("GD-3003")

        assert source is not None
        duplicate = repository.find_duplicate_transaction(source)

    assert duplicate is not None
    assert duplicate.tx_id == "GD-3005-NEAREST"
    assert duplicate.reference_code == source.reference_code == "DH-9981"
    assert (duplicate.created_at - source.created_at).total_seconds() == 3


def test_find_duplicate_transaction_respects_time_window(repository):
    source = repository.get_transaction_by_tx_id("GD-3003")

    assert source is not None
    assert repository.find_duplicate_transaction(source, max_time_gap=timedelta(seconds=7)) is None


def test_find_duplicate_transaction_requires_all_five_matching_fields(database_engine):
    created_at = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    rows = [
        {
            "tx_id": "GD-FILTER-SOURCE",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123456"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-FILTER",
            "money_deducted": True,
            "created_at": created_at,
        },
        {
            "tx_id": "GD-WRONG-OWNER",
            "owner_id": "cus_777",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123456"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-FILTER",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=1),
        },
        {
            "tx_id": "GD-WRONG-REFERENCE",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123456"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-OTHER",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=2),
        },
        {
            "tx_id": "GD-WRONG-AMOUNT",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123457"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-FILTER",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=3),
        },
        {
            "tx_id": "GD-WRONG-MERCHANT",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123456"),
            "merchant_id": "m_ext_01",
            "reference_code": "ORDER-FILTER",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=4),
        },
        {
            "tx_id": "GD-OUTSIDE-WINDOW",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123456"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-FILTER",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=601),
        },
        {
            "tx_id": "GD-VALID-MATCH",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("123456"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-FILTER",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=500),
        },
    ]
    with database_engine.begin() as connection:
        connection.execute(insert(Transaction), rows)

    with Session(database_engine) as session:
        repository = TransactionRepository(session)
        source = repository.get_transaction_by_tx_id("GD-FILTER-SOURCE")
        assert source is not None
        duplicate = repository.find_duplicate_transaction(source)

    assert duplicate is not None
    assert duplicate.tx_id == "GD-VALID-MATCH"


def test_find_duplicate_transaction_includes_600_seconds_and_excludes_601(database_engine):
    created_at = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    rows = [
        {
            "tx_id": "GD-BOUNDARY-SOURCE",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("600000"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-BOUNDARY",
            "money_deducted": True,
            "created_at": created_at,
        },
        {
            "tx_id": "GD-BOUNDARY-600",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("600000"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-BOUNDARY",
            "money_deducted": True,
            "created_at": created_at - timedelta(seconds=600),
        },
        {
            "tx_id": "GD-BOUNDARY-601",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("600000"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-BOUNDARY",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=601),
        },
        {
            "tx_id": "GD-OUTSIDE-ONLY-SOURCE",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("601000"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-OUTSIDE-ONLY",
            "money_deducted": True,
            "created_at": created_at,
        },
        {
            "tx_id": "GD-OUTSIDE-ONLY-601",
            "owner_id": "cus_882",
            "counterparty_id": None,
            "status": TransactionStatus.SUCCESS,
            "amount": Decimal("601000"),
            "merchant_id": "m_772",
            "reference_code": "ORDER-OUTSIDE-ONLY",
            "money_deducted": True,
            "created_at": created_at + timedelta(seconds=601),
        },
    ]
    with database_engine.begin() as connection:
        connection.execute(insert(Transaction), rows)

    with Session(database_engine) as session:
        repository = TransactionRepository(session)
        boundary_source = repository.get_transaction_by_tx_id("GD-BOUNDARY-SOURCE")
        outside_source = repository.get_transaction_by_tx_id("GD-OUTSIDE-ONLY-SOURCE")
        assert boundary_source is not None
        assert outside_source is not None

        boundary_match = repository.find_duplicate_transaction(boundary_source)
        outside_match = repository.find_duplicate_transaction(outside_source)

    assert boundary_match is not None
    assert boundary_match.tx_id == "GD-BOUNDARY-600"
    assert outside_match is None


def test_find_duplicate_transaction_returns_none_without_reference_code():
    mock_session = Mock(spec=Session)
    repository = TransactionRepository(mock_session)
    source = Transaction(
        tx_id="GD-NO-REFERENCE",
        owner_id="cus_882",
        counterparty_id=None,
        status=TransactionStatus.SUCCESS,
        amount=Decimal("100000"),
        merchant_id="m_772",
        reference_code=None,
        money_deducted=True,
        created_at=datetime(2026, 12, 5, tzinfo=UTC),
    )

    assert repository.find_duplicate_transaction(source) is None
    mock_session.scalars.assert_not_called()


def test_find_duplicate_transaction_rejects_negative_window(repository):
    source = repository.get_transaction_by_tx_id("GD-3003")
    assert source is not None

    with pytest.raises(ValueError, match="max_time_gap"):
        repository.find_duplicate_transaction(source, timedelta(seconds=-1))


def test_cross_owner_access_returns_only_standardized_error(repository):
    def read_transaction_as(tx_id: str, authenticated_user_id: str) -> Transaction | dict[str, str] | None:
        transaction = repository.get_transaction_by_tx_id(tx_id)
        if transaction is None:
            return None
        access_error = guard_owner(transaction.owner_id, authenticated_user_id)
        return access_error or transaction

    result = read_transaction_as("GD-9999", "cus_882")

    assert result == {
        "error_code": "NOT_OWNER",
        "message": "Bạn không có quyền truy cập dữ liệu này.",
    }
    assert isinstance(result, dict)
    assert set(result) == {"error_code", "message"}
    for sensitive_field in Transaction.__table__.columns.keys():
        assert sensitive_field not in result


def test_owner_guard_allows_matching_owner():
    assert guard_owner("cus_882", "cus_882") is None


def test_activity_hooks_never_receive_full_sensitive_values(database_engine):
    log_spy = ActivityLogSpy()
    with Session(database_engine) as session:
        repository = TransactionRepository(session, log_activity_hook=log_spy)
        transaction = repository.get_transaction_by_tx_id("GD-9999")
        assert transaction is not None
        denial = guard_owner(transaction.owner_id, "cus_882", log_activity_hook=log_spy)

    assert denial is not None
    assert len(log_spy.events) == 2
    assert all(len(str(event["input_hash"])) == 64 for event in log_spy.events)
    logged_content = repr(log_spy.events)
    for sensitive_value in ("GD-9999", "cus_777", "cus_882", "100000"):
        assert sensitive_value not in logged_content


def test_repository_queries_compile_for_postgresql():
    mock_session = Mock(spec=Session)
    mock_session.scalar.return_value = None
    scalar_result = Mock()
    scalar_result.all.return_value = []
    mock_session.scalars.return_value = scalar_result
    repository = TransactionRepository(mock_session)

    repository.get_transaction_by_tx_id("GD-3003")
    transaction_statement = mock_session.scalar.call_args.args[0]
    repository.get_account_by_account_id("acc_882")
    account_statement = mock_session.scalar.call_args.args[0]
    repository.get_transaction_history(
        "cus_882",
        datetime(2026, 12, 5, tzinfo=UTC),
        datetime(2026, 12, 6, tzinfo=UTC),
    )
    history_statement = mock_session.scalars.call_args.args[0]
    repository.get_recent_transactions("cus_882", 10)
    recent_statement = mock_session.scalars.call_args.args[0]

    source = Transaction(
        tx_id="GD-source",
        owner_id="cus_882",
        counterparty_id=None,
        status=TransactionStatus.SUCCESS,
        amount=Decimal("3200000"),
        merchant_id="m_772",
        reference_code="DH-9981",
        money_deducted=True,
        created_at=datetime(2026, 12, 5, tzinfo=UTC),
    )
    repository.find_duplicate_transaction(source)
    duplicate_statement = mock_session.scalars.call_args.args[0]

    dialect = postgresql.dialect()
    for statement in (
        transaction_statement,
        account_statement,
        history_statement,
        recent_statement,
        duplicate_statement,
    ):
        assert str(statement.compile(dialect=dialect))
