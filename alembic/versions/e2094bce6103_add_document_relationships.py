"""Store derived relationship claims with referential source provenance."""

from alembic import op
import sqlalchemy as sa

revision = "e2094bce6103"
down_revision = "043ec812d789"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("graph_index_version", sa.Integer(), server_default="0", nullable=False))
    op.create_table(
        "document_relationships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("chunk_id", sa.Uuid(), sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("left_key", sa.String(255), nullable=False),
        sa.Column("right_key", sa.String(255), nullable=False),
        sa.Column("left_label", sa.String(240), nullable=False),
        sa.Column("right_label", sa.String(240), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("excerpt", sa.String(600), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
    )
    for column in ("chunk_id", "left_key", "right_key"):
        op.create_index(f"ix_document_relationships_{column}", "document_relationships", [column])


def downgrade() -> None:
    op.drop_table("document_relationships")
    op.drop_column("documents", "graph_index_version")
