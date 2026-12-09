"""Fail deployment unless the canonical v2 production dataset is present."""

from sqlalchemy import inspect, text

from src.services.db import engine

MINIMUM_ROWS = {
    "customer": 3,
    "account": 7,
    "transaction": 21,
    "ledger_entry": 12,
    "conversation": 11,
    "message": 57,
}

REQUIRED_COLUMNS = {
    "transaction": {"partner_status", "partner_reference", "is_simulated"},
    "ticket": {"workflow_version_id"},
}


def main() -> int:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    missing_tables = sorted(set(MINIMUM_ROWS) - tables)
    if missing_tables:
        raise RuntimeError("Missing production tables: " + ", ".join(missing_tables))

    counts: dict[str, int] = {}
    with engine.connect() as connection:
        for table, minimum in MINIMUM_ROWS.items():
            # Table names are constants declared above, never user input.
            count = int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
            counts[table] = count
            if count < minimum:
                raise RuntimeError(f"Production table {table} has {count} rows; expected at least {minimum}")

    for table, required in REQUIRED_COLUMNS.items():
        present = {column["name"] for column in inspector.get_columns(table)}
        missing = sorted(required - present)
        if missing:
            raise RuntimeError(f"Production table {table} is missing columns: {', '.join(missing)}")

    print("Production database ready: " + ", ".join(f"{name}={count}" for name, count in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
