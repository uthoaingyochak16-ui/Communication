"""Who caused a notification (notifications.actor_id).

Revision ID: 20261110_0050
Revises: 20261109_0049
"""
from alembic import op
import sqlalchemy as sa


revision = "20261110_0050"
down_revision = "20261109_0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "actor_id" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("notifications")}:
        op.add_column("notifications", sa.Column("actor_id", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("notifications", "actor_id")
