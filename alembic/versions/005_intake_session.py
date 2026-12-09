"""Bảng `intake_session` — bộ nhớ có cấu trúc của Agent tiếp nhận (R2).

Revision ID: 005_intake_session
Revises: 004_v2_production_schema
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "005_intake_session"
down_revision: str | None = "004_v2_production_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # CI/runtime khởi tạo schema bằng ``Base.metadata.create_all`` trước rồi mới
    # chạy Alembic để kiểm độ tương thích. Vì vậy migration phải chịu được bảng
    # đã tồn tại, thay vì dừng toàn bộ pipeline bằng DuplicateTable.
    inspector = sa.inspect(op.get_bind())
    if "intake_session" not in inspector.get_table_names():
        op.create_table(
            "intake_session",
            sa.Column("conversation_id", sa.String(length=64), primary_key=True),
            sa.Column("customer_id", sa.String(length=64), nullable=False),
            sa.Column("state", sa.String(length=32), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=True),
            sa.Column("reason_code", sa.String(length=100), nullable=True),
            sa.Column("slots", sa.JSON(), nullable=False),
            sa.Column("candidates", sa.JSON(), nullable=False),
            sa.Column("selected_tx_id", sa.String(length=64), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("confirmation_token", sa.String(length=64), nullable=True),
            sa.Column("ticket_id", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["conversation_id"],
                ["conversation.conversation_id"],
                name="fk_intake_session_conversation_id",
            ),
        )

    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("intake_session")}
    if "ix_intake_session_customer_id" not in indexes:
        op.create_index("ix_intake_session_customer_id", "intake_session", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_intake_session_customer_id", table_name="intake_session")
    op.drop_table("intake_session")
