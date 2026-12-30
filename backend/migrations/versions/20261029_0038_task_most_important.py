"""Add the admin-controlled most-important task priority.

Revision ID: 20261029_0038
Revises: 20261028_0037
"""
from alembic import op
import sqlalchemy as sa

revision = "20261029_0038"
down_revision = "20261028_0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tasks",
        sa.Column("is_most_important", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_tasks_is_most_important", "tasks", ["is_most_important"])


def downgrade() -> None:
    op.drop_index("ix_tasks_is_most_important", table_name="tasks")
    op.drop_column("tasks", "is_most_important")
