"""Workflow approval tables migration for v2 (R3).

Revision ID: 001_workflow_approval
Revises:
Create Date: 2026-08-18 22:50:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001_workflow_approval"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # 1. workflow_param
    if "workflow_param" not in existing_tables:
        op.create_table(
            "workflow_param",
            sa.Column("param_version_id", sa.String(length=64), primary_key=True),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="DRAFT"),
            sa.Column("created_by", sa.String(length=128), nullable=False),
            sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("version", name="uq_workflow_param_version"),
        )
        op.create_index("ix_workflow_param_status", "workflow_param", ["status"])

    # 2. workflow_definition
    if "workflow_definition" not in existing_tables:
        op.create_table(
            "workflow_definition",
            sa.Column("workflow_id", sa.String(length=64), primary_key=True),
            sa.Column("category", sa.String(length=100), unique=True, nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    # 3. workflow_version
    if "workflow_version" not in existing_tables:
        op.create_table(
            "workflow_version",
            sa.Column("version_id", sa.String(length=64), primary_key=True),
            sa.Column(
                "workflow_id", sa.String(length=64), sa.ForeignKey("workflow_definition.workflow_id"), nullable=False
            ),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="DRAFT"),
            sa.Column("compiled_artifact", sa.JSON(), nullable=True),
            sa.Column("content_hash", sa.String(length=128), nullable=True),
            sa.Column("source_yaml", sa.Text(), nullable=True),
            sa.Column("authored_by", sa.String(length=128), nullable=False),
            sa.Column("based_on_version", sa.String(length=64), nullable=True),
            sa.Column(
                "param_version_id", sa.String(length=64), sa.ForeignKey("workflow_param.param_version_id"), nullable=True
            ),
            sa.Column("dry_run_report", sa.JSON(), nullable=True),
            sa.Column("dry_run_blocking_flags", sa.JSON(), nullable=True),
            sa.Column("dry_run_orange_flags", sa.JSON(), nullable=True),
            sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
            sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("workflow_id", "version", name="uq_workflow_version_workflow_id_version"),
        )
        op.create_index("ix_workflow_version_workflow_status", "workflow_version", ["workflow_id", "status"])
        op.create_index(
            "uq_workflow_version_one_active",
            "workflow_version",
            ["workflow_id"],
            unique=True,
            sqlite_where=sa.text("status = 'ACTIVE'"),
            postgresql_where=sa.text("status = 'ACTIVE'"),
        )

    # 4. workflow_change_request
    if "workflow_change_request" not in existing_tables:
        op.create_table(
            "workflow_change_request",
            sa.Column("request_id", sa.String(length=64), primary_key=True),
            sa.Column("version_id", sa.String(length=64), sa.ForeignKey("workflow_version.version_id"), nullable=False),
            sa.Column("submitted_by", sa.String(length=128), nullable=False),
            sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("natural_language_input", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="AWAITING_SIGNATURES"),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_workflow_change_request_version", "workflow_change_request", ["version_id"])
        op.create_index("ix_workflow_change_request_status", "workflow_change_request", ["status"])
        op.create_index(
            "uq_workflow_change_request_active_version",
            "workflow_change_request",
            ["version_id"],
            unique=True,
            sqlite_where=sa.text("status = 'AWAITING_SIGNATURES'"),
            postgresql_where=sa.text("status = 'AWAITING_SIGNATURES'"),
        )

    # 5. workflow_signature
    if "workflow_signature" not in existing_tables:
        op.create_table(
            "workflow_signature",
            sa.Column("signature_id", sa.String(length=64), primary_key=True),
            sa.Column(
                "request_id", sa.String(length=64), sa.ForeignKey("workflow_change_request.request_id"), nullable=False
            ),
            sa.Column("approver_id", sa.String(length=128), nullable=False),
            sa.Column("role", sa.String(length=64), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("request_id", "approver_id", name="uq_workflow_signature_request_approver"),
        )
        op.create_index("ix_workflow_signature_request", "workflow_signature", ["request_id"])
        op.create_index("ix_workflow_signature_approver", "workflow_signature", ["approver_id"])


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if "workflow_signature" in existing_tables:
        op.drop_table("workflow_signature")
    if "workflow_change_request" in existing_tables:
        op.drop_table("workflow_change_request")
    if "workflow_version" in existing_tables:
        op.drop_table("workflow_version")
    if "workflow_definition" in existing_tables:
        op.drop_table("workflow_definition")
    if "workflow_param" in existing_tables:
        op.drop_table("workflow_param")
