"""Requests for voluntary return of a mistaken transfer."""

import sqlalchemy as sa

from alembic import op

revision = "008_return_request"
down_revision = "007_payment_posting"


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("return_request"):
        op.create_table(
            "return_request",
            sa.Column("tx_id", sa.String(), sa.ForeignKey("transaction.tx_id"), primary_key=True),
            sa.Column("ticket_id", sa.String(50), sa.ForeignKey("ticket.ticket_id"), unique=True, nullable=False),
            sa.Column("recipient_id", sa.String(), sa.ForeignKey("customer.customer_id"), index=True),
            sa.Column("amount", sa.Numeric(), nullable=False),
            sa.Column("reminded_at", sa.DateTime(timezone=True)),
            sa.Column("responded_at", sa.DateTime(timezone=True)),
            sa.Column("journal_id", sa.String(), unique=True),
            sa.Column("partner_reference", sa.String()),
            sa.Column("reason", sa.String()),
        )


def downgrade():
    op.drop_table("return_request")
