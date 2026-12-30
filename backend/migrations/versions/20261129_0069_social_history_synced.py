"""Social Inbox: when a guest's earlier chats (from before the app was connected) were fetched.

Revision ID: 20261129_0069
Revises: 20261128_0068
"""
from alembic import op
import sqlalchemy as sa


revision = "20261129_0069"
down_revision = "20261128_0068"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_contacts", sa.Column("history_synced_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("social_contacts", "history_synced_at")
