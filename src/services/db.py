"""SQLAlchemy database bootstrap, seed command, and session dependency."""

import argparse
import importlib
import pkgutil
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Column, MetaData, String, Table, create_engine, insert, inspect, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import get_settings


class Base(DeclarativeBase):
    """Base class shared by SQLAlchemy ORM models."""


settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    class_=Session,
)


def _load_model_modules() -> None:
    """Import model modules so their ORM tables are registered on ``Base``."""
    from src import models

    for module in pkgutil.iter_modules(models.__path__, f"{models.__name__}."):
        importlib.import_module(module.name)
    # Role 1 models are intentionally in the top-level package; import explicitly
    # so SQLAlchemy has their FK targets before transaction tables are created.
    importlib.import_module("src.models.customer")
    importlib.import_module("src.models.ticket")


def _ensure_sqlite_parent_directory(bind: Engine) -> None:
    """Create the parent directory for a file-backed SQLite database."""
    if bind.url.get_backend_name() != "sqlite":
        return

    database_path = bind.url.database
    if not database_path or database_path == ":memory:":
        return

    Path(database_path).expanduser().parent.mkdir(parents=True, exist_ok=True)


def _create_nv2_tables_without_customer_model(bind: Engine) -> None:
    """Create NV2 tables while leaving the externally owned customer table untouched."""
    from src.models.activity_log import ActivityLogRecord
    from src.models.ledger import LedgerEntry
    from src.models.transaction import Account, Transaction

    ddl_metadata = MetaData()
    customer_table = Table("customer", ddl_metadata, Column("customer_id", String, primary_key=True))
    account_table = Account.__table__.to_metadata(ddl_metadata)
    transaction_table = Transaction.__table__.to_metadata(ddl_metadata)
    # Sổ cái tham chiếu cả `account` lẫn `transaction` nên phải dựng sau hai bảng đó.
    ledger_table = LedgerEntry.__table__.to_metadata(ddl_metadata)
    activity_log_table = ActivityLogRecord.__table__.to_metadata(ddl_metadata)

    tables = [account_table, transaction_table, ledger_table, activity_log_table]
    if bind.url.get_backend_name() != "sqlite" and not inspect(bind).has_table("customer"):
        # PostgreSQL requires the referenced table to exist before FK creation. This
        # minimal compatibility table is only used when Role 1's customer model is
        # not present in the combined service.
        tables.insert(0, customer_table)

    ddl_metadata.create_all(bind=bind, tables=tables)


def _seed_compatibility_customers(connection) -> None:
    """Seed IDs only when the minimal local customer compatibility table is in use."""
    inspector = inspect(connection)
    if not inspector.has_table("customer"):
        return

    columns = {column["name"] for column in inspector.get_columns("customer")}
    if columns != {"customer_id"}:
        # A real Role 1 customer table owns its own required fields and seed lifecycle.
        return

    customer_table = Table("customer", MetaData(), autoload_with=connection)
    customer_ids = {"cus_882", "cus_777", "cus_910"}
    for customer_id in sorted(customer_ids):
        exists = connection.execute(
            select(customer_table.c.customer_id).where(customer_table.c.customer_id == customer_id)
        ).scalar_one_or_none()
        if exists is None:
            connection.execute(insert(customer_table).values(customer_id=customer_id))


def _sync_postgres_enum_values(bind: Engine) -> None:
    """Bổ sung giá trị enum mới vào kiểu đã tồn tại trên PostgreSQL.

    `create_all` bỏ qua bảng đã có, và nó cũng bỏ qua **kiểu enum** đã có. Nên
    một bản nâng cấp thêm giá trị enum (v2 thêm `account_type = system`) sẽ
    dựng bảng xong rồi chết lúc seed với "invalid input value for enum" — thông
    báo không hề gợi ý rằng nguyên nhân là kiểu cũ còn sót trong volume.

    SQLite lưu enum dạng chuỗi nên không có vấn đề này; đây là đường riêng cho
    PostgreSQL, và nó chỉ **thêm**, không bao giờ xóa giá trị.
    """
    if bind.url.get_backend_name() != "postgresql":
        return

    from sqlalchemy import Enum as SQLAlchemyEnum

    wanted: dict[str, list[str]] = {}
    for table in Base.metadata.tables.values():
        for column in table.columns:
            enum_type = column.type
            if isinstance(enum_type, SQLAlchemyEnum) and enum_type.name:
                wanted.setdefault(enum_type.name, list(enum_type.enums))

    inspector = inspect(bind)
    existing = {item["name"]: set(item["labels"]) for item in inspector.get_enums()}

    # `ALTER TYPE ... ADD VALUE` phải chạy ngoài transaction block.
    with bind.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        for enum_name, labels in wanted.items():
            if enum_name not in existing:
                continue
            for label in labels:
                if label in existing[enum_name]:
                    continue
                connection.execute(
                    text(f"ALTER TYPE {enum_name} ADD VALUE IF NOT EXISTS :label").bindparams(label=label)
                )


def init_db(bind: Engine = engine) -> None:
    """Create registered tables without altering an existing baseline schema."""
    _load_model_modules()
    from src.models.transaction import Account

    model_metadata = Account.metadata
    _ensure_sqlite_parent_directory(bind)
    _sync_postgres_enum_values(bind)
    if "customer" not in model_metadata.tables:
        _create_nv2_tables_without_customer_model(bind)
        return

    model_metadata.create_all(bind=bind)
    _apply_v2_additive_schema(bind)


def _apply_v2_additive_schema(bind: Engine) -> None:
    """Apply the small additive v2 change for existing local SQLite demo DBs.

    Production uses managed migrations; this keeps a developer's pre-v2 SQLite
    file usable without dropping any data.
    """
    if bind.url.get_backend_name() != "sqlite":
        return

    inspector = inspect(bind)
    if inspector.has_table("transaction"):
        existing = {column["name"] for column in inspector.get_columns("transaction")}
        additions = {
            "is_simulated": "BOOLEAN NOT NULL DEFAULT 0",
            "partner_status": "VARCHAR",
            "partner_reference": "VARCHAR",
        }
        with bind.begin() as connection:
            for name, definition in additions.items():
                if name not in existing:
                    connection.execute(text(f'ALTER TABLE "transaction" ADD COLUMN {name} {definition}'))

    if inspector.has_table("conversation"):
        conv_existing = {column["name"] for column in inspector.get_columns("conversation")}
        if "conversation_type" not in conv_existing:
            with bind.begin() as connection:
                connection.execute(
                    text(
                        "ALTER TABLE conversation ADD COLUMN conversation_type VARCHAR(30) NOT NULL DEFAULT 'complaint_intake'"
                    )
                )


def seed_database(bind: Engine = engine) -> dict[str, int]:
    """Upsert the canonical account and transaction fixtures atomically."""
    from src.models.customer import Customer
    from src.models.transaction import Account, Transaction
    from src.services.seed_data import ACCOUNT_SEED_DATA, TRANSACTION_SEED_DATA

    with bind.begin() as connection:
        customer_columns = {column["name"] for column in inspect(connection).get_columns("customer")}
        if {"phone_number", "full_name", "kyc_status", "created_at"} <= customer_columns:
            customer_seed_data = (
                {
                    "customer_id": "cus_882",
                    "phone_number": "0901234567",
                    "full_name": "Hoàng Quốc An",
                    "kyc_status": "verified",
                    "created_at": datetime(2026, 1, 1, tzinfo=UTC),
                },
                {
                    "customer_id": "cus_777",
                    "phone_number": "0907654321",
                    "full_name": "Trần Gia Hân",
                    "kyc_status": "verified",
                    "created_at": datetime(2026, 1, 1, tzinfo=UTC),
                },
                {
                    "customer_id": "cus_910",
                    "phone_number": "0909999999",
                    "full_name": "Lê Quốc Bình",
                    "kyc_status": "unverified",
                    "created_at": datetime(2026, 1, 1, tzinfo=UTC),
                },
            )
            for customer_data in customer_seed_data:
                result = connection.execute(
                    update(Customer.__table__)
                    .where(Customer.customer_id == customer_data["customer_id"])
                    .values(**customer_data)
                )
                if result.rowcount == 0:
                    connection.execute(insert(Customer.__table__).values(**customer_data))
        else:
            _seed_compatibility_customers(connection)

        for account_data in ACCOUNT_SEED_DATA:
            result = connection.execute(
                update(Account.__table__).where(Account.account_id == account_data["account_id"]).values(**account_data)
            )
            if result.rowcount == 0:
                connection.execute(insert(Account.__table__).values(**account_data))

        for transaction_data in TRANSACTION_SEED_DATA:
            result = connection.execute(
                update(Transaction.__table__)
                .where(Transaction.tx_id == transaction_data["tx_id"])
                .values(**transaction_data)
            )
            if result.rowcount == 0:
                connection.execute(insert(Transaction.__table__).values(**transaction_data))

    # Phát hành số dư seed thành bút toán mở sổ. Chạy sau khi tài khoản đã có
    # mặt, và trong session riêng vì `ledger_service` làm việc ở tầng ORM.
    from src.services.ledger_service import ensure_opening_balances

    with Session(bind=bind) as session, session.begin():
        opening_journals = ensure_opening_balances(session)

    # Đoạn hội thoại mẫu chỉ nạp khi bật cờ demo, giống `seed_tickets.json`. R1 và
    # R3 dựng giao diện trên fixture này trước khi có luồng chat thật.
    from src.services.conversation_service import seed_conversations_if_enabled

    conversations = seed_conversations_if_enabled(bind)

    return {
        "accounts": len(ACCOUNT_SEED_DATA),
        "transactions": len(TRANSACTION_SEED_DATA),
        "opening_journals": len(opening_journals),
        "conversations": conversations["conversations"],
        "conversation_messages": conversations["messages"],
    }


def bootstrap_database(*, bind: Engine = engine, seed: bool = False) -> dict[str, int] | None:
    """Initialize database tables and optionally load the canonical fixtures."""
    init_db(bind)
    return seed_database(bind) if seed else None


def check_database_connection(bind: Engine = engine) -> None:
    """Fail fast when the configured database cannot serve a basic query."""
    with bind.connect() as connection:
        connection.execute(text("SELECT 1"))


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and always close it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def main(argv: list[str] | None = None, *, bind: Engine = engine) -> int:
    """Run database bootstrap from ``python -m src.services.db``."""
    parser = argparse.ArgumentParser(description="Initialize the application database")
    parser.add_argument("--seed", action="store_true", help="upsert acceptance-test seed data")
    args = parser.parse_args(argv)

    summary = bootstrap_database(bind=bind, seed=args.seed)
    if summary is None:
        print("Database initialized.")
    else:
        print(
            f"Database initialized and seeded ({summary['accounts']} accounts, {summary['transactions']} transactions)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
