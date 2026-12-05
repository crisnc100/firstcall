"""Record which industry pack each sandbox was seeded from."""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sandbox_sessions",
        sa.Column("industry", sa.String(32), server_default="home", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("sandbox_sessions", "industry")
