"""Add the backward-compatible columns required by the v2 runtime.

Revision ID: 004_v2_production_schema
Revises: 003_conversation_summary
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "004_v2_production_schema"
down_revision: str | None = "003_conversation_summary"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(table_name: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if bind.dialect.name == "postgresql":
        enum_names = {item["name"] for item in inspector.get_enums()}
        if "account_type" in enum_names:
            # PostgreSQL requires ADD VALUE outside the migration transaction.
            with op.get_context().autocommit_block():
                op.execute("ALTER TYPE account_type ADD VALUE IF NOT EXISTS 'system'")

    if "transaction" in tables:
        columns = _column_names("transaction")
        if "partner_status" not in columns:
            op.add_column("transaction", sa.Column("partner_status", sa.String(), nullable=True))
        if "partner_reference" not in columns:
            op.add_column("transaction", sa.Column("partner_reference", sa.String(), nullable=True))
        if "is_simulated" not in columns:
            op.add_column(
                "transaction",
                sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
            )

    if "ticket" in tables and "workflow_version_id" not in _column_names("ticket"):
        op.add_column("ticket", sa.Column("workflow_version_id", sa.String(length=50), nullable=True))


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "ticket" in tables and "workflow_version_id" in _column_names("ticket"):
        op.drop_column("ticket", "workflow_version_id")
    if "transaction" in tables:
        columns = _column_names("transaction")
        for column in ("is_simulated", "partner_reference", "partner_status"):
            if column in columns:
                op.drop_column("transaction", column)
    # PostgreSQL enum values are intentionally not removed: deleting an enum
    # value is destructive and the v1 application safely ignores `system`.
