"""Advanced banner look (text position, photo focus, height …) as one JSON column.

Revision ID: 20261027_0036
Revises: 20261026_0035
"""
from alembic import op
import sqlalchemy as sa

revision = "20261027_0036"
down_revision = "20261026_0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("banners", sa.Column("style", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("banners", "style")
