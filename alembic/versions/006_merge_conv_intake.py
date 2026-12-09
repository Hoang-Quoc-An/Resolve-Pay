"""Hợp nhất hai nhánh migration hội thoại và intake sau khi merge R1/R2.

Revision ID: 006_merge_conv_intake
Revises: 005_conversation_type, 005_intake_session
Create Date: 2026-08-25

Migration này không thay đổi schema. Nó chỉ tạo một Alembic head duy nhất để
``alembic upgrade head`` (CI và các môi trường triển khai) áp dụng đồng thời
hai thay đổi độc lập đã cùng xuất phát từ revision 004.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "006_merge_conv_intake"
down_revision: str | Sequence[str] | None = (
    "005_conversation_type",
    "005_intake_session",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Merge revision: schema đã được tạo ở hai parent revisions."""


def downgrade() -> None:
    """Merge revision: không có schema riêng để rollback."""
