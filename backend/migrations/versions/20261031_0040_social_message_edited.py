"""Social Inbox: remember when staff edited a stored message.

Revision ID: 20261031_0040
Revises: 20261030_0039
"""
from alembic import op
import sqlalchemy as sa

revision = "20261031_0040"
down_revision = "20261030_0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_messages", sa.Column("edited_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("social_messages", "edited_at")
