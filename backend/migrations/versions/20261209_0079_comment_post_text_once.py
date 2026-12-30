"""Keep a post's text once: comments stop carrying their own copy of it (it is read from social_posts).

Only clears copies whose post is stored with its text; nothing else changes.

Revision ID: 20261209_0079
Revises: 20261208_0078
"""
from alembic import op


revision = "20261209_0079"
down_revision = "20261208_0078"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE social_post_comments SET post_text = '', post_url = '' "
        "WHERE post_id IN (SELECT post_id FROM social_posts WHERE message IS NOT NULL AND message <> '')"
    )


def downgrade() -> None:
    pass  # the text is still in social_posts
