"""Add account verification, revocation and Google identity."""

import sqlalchemy as sa
from alembic import op

revision = "6ea0ed6ab020"
down_revision = "e2094bce6103"


def upgrade():
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column(
        "email_verification_required", sa.Boolean(), nullable=False, server_default=sa.false(),
    ))
    op.add_column("users", sa.Column("auth_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("google_subject", sa.String(255)))
    op.create_unique_constraint("uq_users_google_subject", "users", ["google_subject"])
    op.create_table(
        "auth_email_challenges",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("purpose", sa.String(16), primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("auth_email_challenges")
    op.drop_constraint("uq_users_google_subject", "users", type_="unique")
    for column in ("google_subject", "auth_version", "email_verification_required", "email_verified_at"):
        op.drop_column("users", column)
