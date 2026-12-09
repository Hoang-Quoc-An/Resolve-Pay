"""Bảng summary đóng băng cho hồ sơ hội thoại R3 (ADR-009)."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "003_conversation_summary"
down_revision: str | None = "002_conversation_message"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if "conversation_summary" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "conversation_summary",
        sa.Column("summary_id", sa.String(length=64), primary_key=True),
        sa.Column("conversation_id", sa.String(length=64), sa.ForeignKey("conversation.conversation_id"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("message_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id", name="uq_conversation_summary_conversation_id"),
    )
    op.create_index("ix_conversation_summary_conversation_id", "conversation_summary", ["conversation_id"])


def downgrade() -> None:
    op.drop_index("ix_conversation_summary_conversation_id", table_name="conversation_summary")
    op.drop_table("conversation_summary")
