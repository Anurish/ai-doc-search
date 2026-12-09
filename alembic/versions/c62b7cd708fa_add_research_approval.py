"""Add expiring, single-use research approval challenges."""

import sqlalchemy as sa
from alembic import op

revision = "c62b7cd708fa"
down_revision = "b4d8e3a91c76"


def upgrade() -> None:
    op.add_column("research_consents", sa.Column("approval_id", sa.Uuid()))
    op.add_column("research_consents", sa.Column("approval_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("research_consents", "approval_expires_at")
    op.drop_column("research_consents", "approval_id")
