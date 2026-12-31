"""Track active HR sessions and retain activity after account deletion."""

from alembic import op
import sqlalchemy as sa

revision = "0006_active_sessions_and_account_deletion"
down_revision = "0005_candidate_identity_number"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "hr_login_sessions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("account_id", sa.String(length=36), sa.ForeignKey("hr_accounts.id"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_hr_login_sessions_account_id", "hr_login_sessions", ["account_id"])
    op.create_index("ix_hr_login_sessions_last_seen_at", "hr_login_sessions", ["last_seen_at"])
    with op.batch_alter_table("activity_logs") as batch_op:
        batch_op.alter_column("actor_id", existing_type=sa.String(length=36), nullable=True)


def downgrade():
    op.drop_index("ix_hr_login_sessions_last_seen_at", table_name="hr_login_sessions")
    op.drop_index("ix_hr_login_sessions_account_id", table_name="hr_login_sessions")
    op.drop_table("hr_login_sessions")
    op.execute("DELETE FROM activity_logs WHERE actor_id IS NULL")
    with op.batch_alter_table("activity_logs") as batch_op:
        batch_op.alter_column("actor_id", existing_type=sa.String(length=36), nullable=False)
