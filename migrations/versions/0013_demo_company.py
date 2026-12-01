"""Mark companies using demo timing or showing scripted replay data."""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("demo_timing", "demo_replay"):
        op.add_column(
            "orgs", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    op.drop_column("orgs", "demo_replay")
    op.drop_column("orgs", "demo_timing")
