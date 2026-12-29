"""Create candidate profiles."""

from alembic import op
import sqlalchemy as sa

revision = "0001_candidates"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "candidates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=50), nullable=False),
        sa.Column("role", sa.String(length=100), nullable=False),
        sa.Column("current_location", sa.String(length=100), nullable=False),
        sa.Column("preferred_location", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("experience", sa.Float(), nullable=False),
        sa.Column("notice_period", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("current_salary", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("expected_salary", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("education", sa.String(length=240), nullable=False),
        sa.Column("skills", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=100), nullable=False, server_default="select"),
        sa.Column("profile_date", sa.Date(), nullable=False),
        sa.Column("remarks", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("file_path", sa.String(length=255), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("file_type", sa.String(length=20), nullable=True),
        sa.Column("file_mime", sa.String(length=120), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for column in ("email", "phone", "role", "current_location", "status", "profile_date"):
        op.create_index(f"ix_candidates_{column}", "candidates", [column])


def downgrade():
    op.drop_table("candidates")
