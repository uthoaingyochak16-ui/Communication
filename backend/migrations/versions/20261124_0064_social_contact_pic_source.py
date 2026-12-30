"""Social Inbox: profile pictures and where each conversation / message came from (ad, post, link).

Revision ID: 20261124_0064
Revises: 20261123_0063
"""
from alembic import op
import sqlalchemy as sa


revision = "20261124_0064"
down_revision = "20261123_0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("social_contacts", sa.Column("profile_pic", sa.String(), nullable=True, server_default=""))
    op.add_column("social_contacts", sa.Column("source", sa.JSON(), nullable=True))
    op.add_column("social_messages", sa.Column("source", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("social_messages", "source")
    op.drop_column("social_contacts", "source")
    op.drop_column("social_contacts", "profile_pic")
