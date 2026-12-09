"""Add scoped research consent and conversation memory cutoff."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "b4d8e3a91c76"
down_revision = "ac37bf02169e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversations", sa.Column("memory_after", sa.Integer(), nullable=True))
    op.add_column("messages", sa.Column("research_outcome", sa.String(48), nullable=True))
    op.create_table(
        "research_consents",
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("submission_hash", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("document_ids", ARRAY(sa.Uuid()), nullable=False),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("research_consents")
    op.drop_column("messages", "research_outcome")
    op.drop_column("conversations", "memory_after")
