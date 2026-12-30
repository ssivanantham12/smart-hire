"""Add an optional unique candidate identity number."""

from alembic import op
import sqlalchemy as sa

revision = "0005_candidate_identity_number"
down_revision = "0004_hr_admin_accounts"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("candidates") as batch_op:
        batch_op.add_column(sa.Column("identity_number", sa.String(length=32), nullable=True))
        batch_op.create_unique_constraint("uq_candidates_identity_number", ["identity_number"])


def downgrade():
    with op.batch_alter_table("candidates") as batch_op:
        batch_op.drop_constraint("uq_candidates_identity_number", type_="unique")
        batch_op.drop_column("identity_number")
