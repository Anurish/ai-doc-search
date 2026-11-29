"""add document name to citations

Revision ID: 2f6a1c8d4b70
Revises: e77a1ce278aa
Create Date: 2026-11-21
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "2f6a1c8d4b70"
down_revision: str | Sequence[str] | None = "e77a1ce278aa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "citations",
        sa.Column("document_name", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("citations", "document_name")
