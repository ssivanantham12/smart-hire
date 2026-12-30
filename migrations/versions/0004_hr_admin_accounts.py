"""Add HR administrator roles for managed HR accounts."""

from alembic import op
import sqlalchemy as sa

revision = "0004_hr_admin_accounts"
down_revision = "0003_preferred_locations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "hr_accounts",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade():
    op.drop_column("hr_accounts", "is_admin")
