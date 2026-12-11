"""Add policy applicability metadata without modifying document identities."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "043ec812d789"
down_revision = "c62b7cd708fa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("policy_metadata", JSONB(), nullable=True))
    op.add_column("documents", sa.Column("policy_sync_pending", sa.Boolean(),
                                         server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column("documents", "policy_sync_pending")
    op.drop_column("documents", "policy_metadata")
