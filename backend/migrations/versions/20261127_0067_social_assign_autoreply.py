"""Social Inbox: a guest can be assigned to a staff member; automatic messages are off per conversation by default.

Revision ID: 20261127_0067
Revises: 20261126_0066
"""
from alembic import op
import sqlalchemy as sa


revision = "20261127_0067"
down_revision = "20261126_0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_guests", sa.Column("assigned_to", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("social_guests", sa.Column("assigned_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("social_guests", sa.Column("assigned_at", sa.DateTime(), nullable=True))
    op.create_index("ix_social_guests_assigned_to", "social_guests", ["assigned_to"])
    # automatic messages: off in every conversation until someone switches them on there
    op.execute("UPDATE social_contacts SET bot_paused = true")


def downgrade() -> None:
    op.drop_index("ix_social_guests_assigned_to", "social_guests")
    op.drop_column("social_guests", "assigned_at")
    op.drop_column("social_guests", "assigned_by")
    op.drop_column("social_guests", "assigned_to")
