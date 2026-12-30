"""Mark the next follow-up a communicator schedules for their own guest, so it
does not use up that day's new-task limit.

Revision ID: 20261025_0034
Revises: 20261024_0033
"""
from alembic import op
import sqlalchemy as sa

revision = "20261025_0034"
down_revision = "20261024_0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("is_next_followup", sa.Boolean(), nullable=False, server_default=sa.false()))
    # follow-ups made by the completion cycle before this column existed
    op.execute("UPDATE tasks SET is_next_followup = true WHERE followup_id IS NOT NULL AND root_task_id IS NOT NULL")


def downgrade() -> None:
    op.drop_column("tasks", "is_next_followup")
