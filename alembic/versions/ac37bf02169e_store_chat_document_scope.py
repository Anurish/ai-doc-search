"""Store the source selection that applied to each assistant reply."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "ac37bf02169e"
down_revision = "60f29cbf3d18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("document_ids", postgresql.ARRAY(sa.Uuid())))


def downgrade() -> None:
    op.drop_column("messages", "document_ids")
