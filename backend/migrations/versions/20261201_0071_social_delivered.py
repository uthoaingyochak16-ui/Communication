"""Social Inbox: when our message reached the guest's phone (delivery receipt), for WhatsApp-style ticks.

Revision ID: 20261201_0071
Revises: 20261130_0070
"""
from alembic import op
import sqlalchemy as sa


revision = "20261201_0071"
down_revision = "20261130_0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_messages", sa.Column("delivered_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("social_messages", "delivered_at")
