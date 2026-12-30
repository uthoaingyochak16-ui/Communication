"""Social Inbox: who read a guest's message first, and when the guest saw ours.

Revision ID: 20261130_0070
Revises: 20261129_0069
"""
from alembic import op
import sqlalchemy as sa


revision = "20261130_0070"
down_revision = "20261129_0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_messages", sa.Column("read_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("social_messages", sa.Column("guest_read_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("social_messages", "guest_read_at")
    op.drop_column("social_messages", "read_by")
