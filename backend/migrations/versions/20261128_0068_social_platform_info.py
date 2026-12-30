"""Social Inbox: the profile details each platform (Meta API) gives about a guest.

Revision ID: 20261128_0068
Revises: 20261127_0067
"""
from alembic import op
import sqlalchemy as sa


revision = "20261128_0068"
down_revision = "20261127_0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_contacts", sa.Column("platform_info", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("social_contacts", "platform_info")
