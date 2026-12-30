"""Remember when Claude actually connected (the "connected" sign in Settings).

Revision ID: 20261024_0033
Revises: 20261023_0032
"""
from alembic import op
import sqlalchemy as sa

revision = "20261024_0033"
down_revision = "20261023_0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("claude_connections", sa.Column("first_connected_at", sa.DateTime(), nullable=True))
    op.add_column("claude_connections", sa.Column("last_connected_at", sa.DateTime(), nullable=True))
    op.add_column("claude_connections", sa.Column("client_name", sa.String(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("claude_connections", "client_name")
    op.drop_column("claude_connections", "last_connected_at")
    op.drop_column("claude_connections", "first_connected_at")
