"""Keep each beta browser's sandbox and selected person together."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_users_org_id_id", "users", ["org_id", "id"])
    op.create_table(
        "sandbox_sessions",
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("orgs.id"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("paid_reads", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id", "user_id"], ["users.org_id", "users.id"], name="sandbox_user_in_org"
        ),
    )
    op.create_index("ix_sandbox_sessions_created_at", "sandbox_sessions", ["created_at"])


def downgrade() -> None:
    op.drop_table("sandbox_sessions")
    op.drop_constraint("uq_users_org_id_id", "users", type_="unique")
