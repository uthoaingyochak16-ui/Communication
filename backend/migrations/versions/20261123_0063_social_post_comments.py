"""Social Inbox: comments on Facebook Page and Instagram posts.

Revision ID: 20261123_0063
Revises: 20261122_0062
"""
from alembic import op
import sqlalchemy as sa


revision = "20261123_0063"
down_revision = "20261122_0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "social_post_comments",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("channel_id", sa.String(length=32), sa.ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("platform", sa.String(length=16), nullable=False, server_default="facebook"),
        sa.Column("page_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("post_id", sa.String(length=160), nullable=False),
        sa.Column("comment_id", sa.String(length=160), nullable=False, unique=True),
        sa.Column("parent_id", sa.String(length=160), nullable=True),
        sa.Column("from_id", sa.String(length=64), nullable=True),
        sa.Column("from_name", sa.String(length=160), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("post_text", sa.Text(), nullable=True),
        sa.Column("post_url", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=12), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="new"),
        sa.Column("liked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("private_replied", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reply_text", sa.Text(), nullable=True),
        sa.Column("reply_comment_id", sa.String(length=160), nullable=True),
        sa.Column("replied_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("replied_at", sa.DateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_social_post_comments_channel_id", "social_post_comments", ["channel_id"])
    op.create_index("ix_social_post_comments_platform", "social_post_comments", ["platform"])
    op.create_index("ix_social_post_comments_post_id", "social_post_comments", ["post_id"])
    op.create_index("ix_social_post_comments_status", "social_post_comments", ["status"])
    op.create_index("ix_social_post_comments_received_at", "social_post_comments", ["received_at"])


def downgrade() -> None:
    op.drop_table("social_post_comments")
