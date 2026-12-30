"""Personal Claude (MCP) connections — Claude works as the account.

Revision ID: 20261023_0032
Revises: 20261022_0031
"""
from alembic import op
import sqlalchemy as sa

revision = "20261023_0032"
down_revision = "20261022_0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "claude_connections",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(), nullable=False, server_default="Claude Desktop"),
        sa.Column("token_hash", sa.String(), nullable=False, unique=True),
        sa.Column("token_hint", sa.String(), nullable=False, server_default=""),
        sa.Column("can_write", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_claude_connections_user_id", "claude_connections", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_claude_connections_user_id", table_name="claude_connections")
    op.drop_table("claude_connections")
