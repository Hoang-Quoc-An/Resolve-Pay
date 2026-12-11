import importlib
import os
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock

os.environ["TESTING"] = "true"
os.environ["ENABLE_DEMO_FIXTURES"] = "true"
os.environ.setdefault("APP_ENV", "test")

# Cô lập database của bộ test khỏi database phát triển.
#
# `src.config` đọc `.env`, nên nếu không ép ở đây thì `pytest` sẽ chạy thẳng trên
# `data/app.db` và ghi đè dữ liệu demo của người đang phát triển — kể cả các test
# gọi `clear_approval_store()` để dọn sạch bảng phê duyệt. Phải đặt trước khi
# `src.*` được import lần đầu vì engine SQLAlchemy dựng ngay lúc import.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite:///./data/pytest.db")

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker

from src.main import app
from src.models.transaction import Transaction, TransactionStatus
from src.services.db import init_db, seed_database


@pytest.fixture(scope="session", autouse=True)
def canonical_test_database():
    """Ensure integration and execution tests have the same verified upstream identities."""
    init_db()
    seed_database()


@pytest_asyncio.fixture
async def client():
    """Async HTTP client for testing API endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def mock_llm():
    """Mock LLM to avoid calling OpenAI during tests.

    Usage in test:
        def test_something(mock_llm):
            # LLM calls will return mock response instead of hitting OpenAI
            ...
    """
    mock = AsyncMock()
    mock.ainvoke.return_value = AsyncMock(content="Mocked LLM response")
    return mock


@pytest.fixture
def seed_duplicate_evidence():
    """Record the payment requests and debits in the historical test examples."""
    from sqlalchemy.orm import Session
    from src.models.transfer_intent import PaymentPosting, TransferIntent, TransferIntentStatus
    from src.services.ledger_service import post_transfer

    def seed(engine):
        with Session(engine) as db, db.begin():
            for first, second in [("GD-3003", "GD-3004"), ("GD-1101", "GD-1102-MATCH"), ("GD-EXT-01", "GD-EXT-02")]:
                tx = db.get(Transaction, first)
                db.add(
                    TransferIntent(
                        intent_id=first,
                        owner_id=tx.owner_id,
                        idempotency_key=first,
                        status=TransferIntentStatus.POSTED,
                        tx_id=first,
                        created_at=tx.created_at,
                    )
                )
                db.flush()
                for tx_id in (first, second):
                    db.add(PaymentPosting(tx_id=tx_id, intent_id=first))
                    post_transfer(
                        db,
                        from_account_id="acc_882",
                        to_account_id=tx.merchant_id,
                        amount=tx.amount,
                        tx_id=tx_id,
                        created_at=db.get(Transaction, tx_id).created_at,
                    )

    return seed


@pytest.fixture
def engine_database(tmp_path, monkeypatch, seed_duplicate_evidence):
    """Run Role 3 engine tests against the real NV2 tools and a file-backed DB."""
    engine = create_engine(f"sqlite:///{tmp_path / 'engine-integration.db'}")
    init_db(engine)
    seed_database(engine)
    seed_duplicate_evidence(engine)
    with engine.begin() as connection:
        connection.execute(
            insert(Transaction),
            [
                {
                    "tx_id": "GD-1001-FRAUD",
                    "owner_id": "cus_882",
                    "counterparty_id": "cus_999",
                    "status": TransactionStatus.SUCCESS,
                    "amount": Decimal("500000"),
                    "merchant_id": None,
                    "reference_code": None,
                    "money_deducted": True,
                    "created_at": datetime(2026, 12, 5, 11, 15, tzinfo=UTC),
                },
                {
                    "tx_id": "GD-2002-FAILED",
                    "owner_id": "cus_882",
                    "counterparty_id": "cus_910",
                    "status": TransactionStatus.FAILED,
                    "amount": Decimal("1500000"),
                    "merchant_id": None,
                    "reference_code": None,
                    "money_deducted": True,
                    "created_at": datetime(2026, 12, 5, 11, 30, tzinfo=UTC),
                },
                {
                    "tx_id": "GD-4004",
                    "owner_id": "cus_882",
                    "counterparty_id": None,
                    "status": TransactionStatus.SUCCESS,
                    "amount": Decimal("5000000"),
                    "merchant_id": "m_772",
                    "reference_code": "HP-4004",
                    "money_deducted": True,
                    "created_at": datetime(2026, 12, 5, 12, 0, tzinfo=UTC),
                },
            ],
        )
    test_session_factory = sessionmaker(bind=engine)

    for module_name in (
        "src.agents.tools.get_transaction_status",
        "src.agents.tools.get_transaction_history",
        "src.agents.tools.check_duplicate_transaction",
        "src.agents.tools.check_partner_bank_status",
        "src.agents.tools.check_fraud_signal",
    ):
        module = importlib.import_module(module_name)
        monkeypatch.setattr(module, "SessionLocal", test_session_factory)

    return engine
