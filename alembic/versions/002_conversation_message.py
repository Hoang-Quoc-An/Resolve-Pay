"""Bảng `conversation` và `message` cho kênh hội thoại v3 (R2).

Revision ID: 002_conversation_message
Revises: 001_workflow_approval
Create Date: 2026-08-23 10:00:00.000000

Đặc tả: `docs/02-nghiep-vu/03-chinh-sach-va-hoi-thoai.md` §5.

`ticket_id` nullable và **không** có khóa ngoại sang `ticket`: thread sinh trước
ticket, và có thread không bao giờ sinh ticket. `UNIQUE(ticket_id)` giữ ràng buộc
"mỗi ticket đúng một thread" — cả SQLite lẫn PostgreSQL đều coi NULL là khác
nhau nên nhiều thread chưa gắn ticket vẫn cùng tồn tại.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002_conversation_message"
down_revision: str | None = "001_workflow_approval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "conversation" not in existing_tables:
        op.create_table(
            "conversation",
            sa.Column("conversation_id", sa.String(length=64), primary_key=True),
            sa.Column("customer_id", sa.String(length=50), sa.ForeignKey("customer.customer_id"), nullable=False),
            sa.Column("ticket_id", sa.String(length=64), nullable=True),
            sa.Column("parent_ticket_id", sa.String(length=64), nullable=True),
            sa.Column(
                "phase",
                sa.Enum("OPEN", "LOCKED", "ENDED", name="conversation_phase"),
                nullable=False,
                server_default="OPEN",
            ),
            sa.Column("locked_reason", sa.String(length=50), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("ticket_id", name="uq_conversation_ticket_id"),
        )
        op.create_index("ix_conversation_customer_id", "conversation", ["customer_id"])
        op.create_index("ix_conversation_phase", "conversation", ["phase"])

    if "message" not in existing_tables:
        op.create_table(
            "message",
            sa.Column("message_id", sa.String(length=64), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.String(length=64),
                sa.ForeignKey("conversation.conversation_id"),
                nullable=False,
            ),
            sa.Column("seq", sa.Integer(), nullable=False),
            sa.Column(
                "role",
                sa.Enum("customer", "agent", "system", name="message_role"),
                nullable=False,
            ),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ticket_state", sa.String(length=50), nullable=True),
            # Idempotency của seam S-12: một `(thread, target_state)` sinh đúng một
            # message hệ thống. Message của khách mang `ticket_state = NULL` nên
            # không đụng ràng buộc này.
            sa.UniqueConstraint("conversation_id", "ticket_state", name="uq_message_conversation_ticket_state"),
            sa.UniqueConstraint("conversation_id", "seq", name="uq_message_conversation_seq"),
        )
        op.create_index("ix_message_conversation_id", "message", ["conversation_id"])


def downgrade() -> None:
    """Gỡ hai bảng. Transcript là bằng chứng — chỉ chạy khi chắc chắn không cần nữa."""
    op.drop_index("ix_message_conversation_id", table_name="message")
    op.drop_table("message")
    op.drop_index("ix_conversation_phase", table_name="conversation")
    op.drop_index("ix_conversation_customer_id", table_name="conversation")
    op.drop_table("conversation")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sa.Enum(name="message_role").drop(bind, checkfirst=True)
        sa.Enum(name="conversation_phase").drop(bind, checkfirst=True)
