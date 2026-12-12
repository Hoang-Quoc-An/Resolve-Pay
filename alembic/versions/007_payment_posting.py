"""Track transaction membership of new payment requests."""

from alembic import op
import sqlalchemy as sa

revision = "007_payment_posting"
down_revision = "006_merge_conv_intake"
branch_labels = None
depends_on = None


def upgrade():
    if "payment_posting" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "payment_posting",
            sa.Column("tx_id", sa.String(), sa.ForeignKey("transaction.tx_id"), primary_key=True),
            sa.Column("intent_id", sa.String(), sa.ForeignKey("transfer_intent.intent_id"), nullable=False),
        )
        op.create_index("ix_payment_posting_intent_id", "payment_posting", ["intent_id"])


def downgrade():
    op.drop_table("payment_posting")
