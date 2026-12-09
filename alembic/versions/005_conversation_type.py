"""Thêm cột conversation_type và index phân loại cho bảng conversation (R1).

Revision ID: 005_conversation_type
Revises: 004_v2_production_schema
Create Date: 2026-08-25 15:50:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "005_conversation_type"
down_revision: str | None = "004_v2_production_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(table_name: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table_name)}


def _index_names(table_name: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table_name)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "conversation" in tables:
        columns = _column_names("conversation")
        if "conversation_type" not in columns:
            if bind.dialect.name == "postgresql":
                enum_names = {item["name"] for item in inspector.get_enums()}
                if "conversation_type" not in enum_names:
                    conversation_type_enum = sa.Enum(
                        "complaint_intake", "policy_qa", name="conversation_type"
                    )
                    conversation_type_enum.create(bind, checkfirst=True)
                op.add_column(
                    "conversation",
                    sa.Column(
                        "conversation_type",
                        sa.Enum("complaint_intake", "policy_qa", name="conversation_type"),
                        nullable=False,
                        server_default="complaint_intake",
                    ),
                )
            else:
                op.add_column(
                    "conversation",
                    sa.Column(
                        "conversation_type",
                        sa.String(length=30),
                        nullable=False,
                        server_default="complaint_intake",
                    ),
                )

        indexes = _index_names("conversation")
        if "ix_conversation_customer_type" not in indexes:
            op.create_index(
                "ix_conversation_customer_type",
                "conversation",
                ["customer_id", "conversation_type"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "conversation" in tables:
        indexes = _index_names("conversation")
        if "ix_conversation_customer_type" in indexes:
            op.drop_index("ix_conversation_customer_type", table_name="conversation")

        columns = _column_names("conversation")
        if "conversation_type" in columns:
            op.drop_column("conversation", "conversation_type")

    if bind.dialect.name == "postgresql":
        sa.Enum(name="conversation_type").drop(bind, checkfirst=True)
