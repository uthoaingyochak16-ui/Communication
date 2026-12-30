"""Social Inbox Meta tools: conversation labels, Page insights per day, Page reviews.

* social_labels, social_contact_labels: team-wide labels on conversations
* social_page_stats: one row per Page / Instagram account per day (followers, reach, views, engagement, follows)
* social_page_reviews: Facebook Page recommendations / reviews and our reply

New tables only (Lead Ads, ice breakers and the keyword filter need no schema: contacts / leads / app_settings).
Additive and idempotent; working downgrade.

Revision ID: 20270106_0106
Revises: 20270105_0105
"""
from alembic import op
import sqlalchemy as sa


revision = "20270106_0106"
down_revision = "20270105_0105"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    have = _tables()
    if "social_labels" not in have:
        op.create_table(
            "social_labels",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(60), nullable=False, unique=True),
            sa.Column("color", sa.String(16), nullable=False, server_default="blue"),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
    if "social_contact_labels" not in have:
        op.create_table(
            "social_contact_labels",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("label_id", sa.Integer(), sa.ForeignKey("social_labels.id", ondelete="CASCADE"), nullable=False),
            sa.Column("added_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("added_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("contact_id", "label_id", name="uq_social_contact_label"),
        )
        op.create_index("ix_social_contact_labels_contact_id", "social_contact_labels", ["contact_id"])
        op.create_index("ix_social_contact_labels_label_id", "social_contact_labels", ["label_id"])
    if "social_page_stats" not in have:
        op.create_table(
            "social_page_stats",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("channel_id", sa.String(32), sa.ForeignKey("social_channels.id", ondelete="CASCADE"), nullable=False),
            sa.Column("platform", sa.String(16), nullable=False, server_default="facebook"),
            sa.Column("day", sa.Date(), nullable=False),
            sa.Column("followers", sa.Integer(), nullable=True),
            sa.Column("reach", sa.Integer(), nullable=True),
            sa.Column("views", sa.Integer(), nullable=True),
            sa.Column("engagement", sa.Integer(), nullable=True),
            sa.Column("new_follows", sa.Integer(), nullable=True),
            sa.Column("unfollows", sa.Integer(), nullable=True),
            sa.Column("extra", sa.JSON(), nullable=True),
            sa.Column("fetched_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("channel_id", "day", name="uq_social_page_stat_day"),
        )
        op.create_index("ix_social_page_stats_channel_id", "social_page_stats", ["channel_id"])
        op.create_index("ix_social_page_stats_day", "social_page_stats", ["day"])
    if "social_page_reviews" not in have:
        op.create_table(
            "social_page_reviews",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("channel_id", sa.String(32), sa.ForeignKey("social_channels.id", ondelete="CASCADE"), nullable=False),
            sa.Column("review_key", sa.String(200), nullable=False, unique=True),
            sa.Column("story_id", sa.String(120), nullable=True),
            sa.Column("reviewer_id", sa.String(64), nullable=True),
            sa.Column("reviewer_name", sa.String(160), nullable=False, server_default=""),
            sa.Column("recommendation", sa.String(16), nullable=False, server_default=""),
            sa.Column("rating", sa.Integer(), nullable=True),
            sa.Column("text", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_time", sa.DateTime(), nullable=True),
            sa.Column("reply_text", sa.Text(), nullable=True),
            sa.Column("replied_at", sa.DateTime(), nullable=True),
            sa.Column("replied_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("fetched_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_social_page_reviews_channel_id", "social_page_reviews", ["channel_id"])
        op.create_index("ix_social_page_reviews_created_time", "social_page_reviews", ["created_time"])


def downgrade() -> None:
    have = _tables()
    for table in ("social_page_reviews", "social_page_stats", "social_contact_labels", "social_labels"):
        if table in have:
            op.drop_table(table)
