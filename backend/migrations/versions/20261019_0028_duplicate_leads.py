"""Mark a repeat registration of the same guest for the same event (within
24 h of a complete one) as a duplicate awaiting a keep / remove decision.

Revision ID: 20261019_0028
Revises: 20261018_0027
"""
from alembic import op
import sqlalchemy as sa

revision = "20261019_0028"
down_revision = "20261018_0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("duplicate_of_task_id", sa.BigInteger(), nullable=True))
    op.add_column("tasks", sa.Column("duplicate_pending", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_foreign_key(
        "fk_tasks_duplicate_of_task_id", "tasks", "tasks", ["duplicate_of_task_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_tasks_duplicate_of_task_id", "tasks", type_="foreignkey")
    op.drop_column("tasks", "duplicate_pending")
    op.drop_column("tasks", "duplicate_of_task_id")
