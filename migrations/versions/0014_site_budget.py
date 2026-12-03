"""Keep beta model spend independently of company data."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "site_budget_ledger",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("spent_usd", sa.Numeric(18, 9), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    op.drop_table("site_budget_ledger")
