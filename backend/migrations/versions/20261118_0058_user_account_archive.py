"""Deleted accounts are archived (restorable by phone / email) + an account log."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_0058"
down_revision = "20261117_0057"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.add_column("users", sa.Column("deleted_by", sa.String(), nullable=True))
    op.add_column("users", sa.Column("archived_phone_key", sa.String(), nullable=True))
    op.add_column("users", sa.Column("archived_email_key", sa.String(), nullable=True))
    op.add_column("users", sa.Column("archive", sa.JSON(), nullable=True))
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])
    op.create_index("ix_users_archived_phone_key", "users", ["archived_phone_key"])
    op.create_index("ix_users_archived_email_key", "users", ["archived_email_key"])
    op.create_table(
        "user_account_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("actor_id", sa.String(), nullable=True),
        sa.Column("actor_name", sa.String(), nullable=False, server_default=""),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_user_account_logs_user_id", "user_account_logs", ["user_id"])
    op.create_index("ix_user_account_logs_created_at", "user_account_logs", ["created_at"])

def downgrade():
    op.drop_table("user_account_logs")
    for name in ("ix_users_archived_email_key", "ix_users_archived_phone_key", "ix_users_deleted_at"):
        op.drop_index(name, table_name="users")
    for column in ("archive", "archived_email_key", "archived_phone_key", "deleted_by", "deleted_at"):
        op.drop_column("users", column)
