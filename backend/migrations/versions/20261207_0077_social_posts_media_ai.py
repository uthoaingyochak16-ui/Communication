"""Social Inbox → পোস্ট: playable video, AI comment agent bookkeeping.

ADDITIVE ONLY — three nullable / defaulted columns; nothing existing changes.
* social_posts.video_url            the video file Meta serves for a video / reel (played in the app)
* social_post_replies.source        staff | ai — who wrote a Page reply / comment / message from here
* social_post_comments.ai_checked_at when the AI comment agent looked at the comment (once per comment)

Revision ID: 20261207_0077
Revises: 20261206_0076
"""
from alembic import op
import sqlalchemy as sa


revision = "20261207_0077"
down_revision = "20261206_0076"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "video_url" not in _columns("social_posts"):
        op.add_column("social_posts", sa.Column("video_url", sa.Text(), nullable=True))
    if "source" not in _columns("social_post_replies"):
        op.add_column("social_post_replies", sa.Column("source", sa.String(length=8), nullable=False, server_default="staff"))
    if "ai_checked_at" not in _columns("social_post_comments"):
        op.add_column("social_post_comments", sa.Column("ai_checked_at", sa.DateTime(), nullable=True))
        op.create_index("ix_social_post_comments_ai_checked_at", "social_post_comments", ["ai_checked_at"])


def downgrade() -> None:
    op.drop_index("ix_social_post_comments_ai_checked_at", table_name="social_post_comments")
    op.drop_column("social_post_comments", "ai_checked_at")
    op.drop_column("social_post_replies", "source")
    op.drop_column("social_posts", "video_url")
