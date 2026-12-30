"""Store per-user daily task/call totals for report auto-fill.

Revision ID: 20261229_0098
Revises: 20261228_0097
"""
from alembic import op
import sqlalchemy as sa


revision = "20261229_0098"
down_revision = "20261228_0097"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if "daily_task_activity" in _tables():
        return
    op.create_table(
        "daily_task_activity",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.String(length=10), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "day", name="uq_daily_task_activity_user_day"),
    )
    op.create_index("ix_daily_task_activity_day", "daily_task_activity", ["day"])


def downgrade() -> None:
    if "daily_task_activity" not in _tables():
        return
    op.drop_index("ix_daily_task_activity_day", table_name="daily_task_activity")
    op.drop_table("daily_task_activity")
