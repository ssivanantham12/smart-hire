"""Add second and third preferred candidate locations."""

from alembic import op
import sqlalchemy as sa

revision = "0003_preferred_locations"
down_revision = "0002_hr_activity"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "candidates",
        sa.Column("preferred_location_2", sa.String(length=160), nullable=False, server_default=""),
    )
    op.add_column(
        "candidates",
        sa.Column("preferred_location_3", sa.String(length=160), nullable=False, server_default=""),
    )


def downgrade():
    op.drop_column("candidates", "preferred_location_3")
    op.drop_column("candidates", "preferred_location_2")
