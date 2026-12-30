"""Social Inbox → পোস্ট: a local copy of the connected Facebook Pages' and Instagram accounts' posts.

ADDITIVE ONLY — one new table, plus an index on the existing comment table (post_id, status) so each post's
"new comments" count is cheap. Nothing existing is changed or removed.

Revision ID: 20261206_0076
Revises: 20261205_0075
"""
from alembic import op
import sqlalchemy as sa


revision = "20261206_0076"
down_revision = "20261205_0075"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if "social_posts" not in _tables():
        op.create_table(
            "social_posts",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("channel_id", sa.String(length=32), sa.ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True),
            sa.Column("platform", sa.String(length=16), nullable=False, server_default="facebook"),
            sa.Column("page_id", sa.String(length=64), nullable=False, server_default=""),
            sa.Column("post_id", sa.String(length=160), nullable=False, unique=True),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("media_type", sa.String(length=24), nullable=True),
            sa.Column("picture", sa.Text(), nullable=True),
            sa.Column("permalink", sa.Text(), nullable=True),
            sa.Column("created_time", sa.DateTime(), nullable=True),
            sa.Column("reactions", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("comments", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("shares", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("views", sa.Integer(), nullable=True),
            sa.Column("reach", sa.Integer(), nullable=True),
            sa.Column("liked", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_comment_at", sa.DateTime(), nullable=True),
            sa.Column("insights_at", sa.DateTime(), nullable=True),
            sa.Column("synced_at", sa.DateTime(), nullable=True),
            sa.Column("removed", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index("ix_social_posts_channel_id", "social_posts", ["channel_id"])
        op.create_index("ix_social_posts_platform", "social_posts", ["platform"])
        op.create_index("ix_social_posts_created_time", "social_posts", ["created_time"])
        op.create_index("ix_social_posts_removed", "social_posts", ["removed"])
        op.create_index("ix_social_posts_activity", "social_posts", ["last_comment_at", "created_time"])
    if "social_post_replies" not in _tables():
        op.create_table(
            "social_post_replies",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("post_id", sa.String(length=160), nullable=False),
            sa.Column("comment_id", sa.String(length=160), nullable=True),
            sa.Column("parent_id", sa.String(length=160), nullable=True),
            sa.Column("kind", sa.String(length=12), nullable=False, server_default="reply"),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        for col in ("post_id", "comment_id", "parent_id", "user_id", "created_at"):
            op.create_index(f"ix_social_post_replies_{col}", "social_post_replies", [col])
    if "ix_social_post_comments_post_status" not in _indexes("social_post_comments"):
        op.create_index("ix_social_post_comments_post_status", "social_post_comments", ["post_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_social_post_comments_post_status", table_name="social_post_comments")
    op.drop_table("social_post_replies")
    op.drop_table("social_posts")
