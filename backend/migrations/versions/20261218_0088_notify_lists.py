"""Social Inbox → জানানোর তালিকা: guests who asked to be told later, one list per topic.

ADDITIVE ONLY — two new tables (notify_topics, notify_requests). No existing table, column or row is changed.
Idempotent: every table / index is created only when it is not there yet.

Revision ID: 20261218_0088
Revises: 20261217_0087
"""
from alembic import op
import sqlalchemy as sa


revision = "20261218_0088"
down_revision = "20261217_0087"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if "notify_topics" not in _tables():
        op.create_table(
            "notify_topics",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("keywords", sa.String(length=400), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="open"),
            sa.Column("auto_share", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("update_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("update_source", sa.JSON(), nullable=True),
            sa.Column("update_at", sa.DateTime(), nullable=True),
            sa.Column("checked_at", sa.DateTime(), nullable=True),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
        )
    for name, cols in (("ix_notify_topics_status", ["status"]), ("ix_notify_topics_created_at", ["created_at"])):
        if name not in _indexes("notify_topics"):
            op.create_index(name, "notify_topics", cols)

    if "notify_requests" not in _tables():
        op.create_table(
            "notify_requests",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("topic_id", sa.Integer(), sa.ForeignKey("notify_topics.id", ondelete="CASCADE"), nullable=False),
            sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("question", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="waiting"),
            sa.Column("added_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("sent_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("sent_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("error", sa.String(length=300), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("notified_at", sa.DateTime(), nullable=True),
            sa.Column("done_at", sa.DateTime(), nullable=True),
            sa.Column("done_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        )
    for name, cols in (("ix_notify_requests_topic_id", ["topic_id"]), ("ix_notify_requests_contact_id", ["contact_id"]),
                       ("ix_notify_requests_status", ["status"])):
        if name not in _indexes("notify_requests"):
            op.create_index(name, "notify_requests", cols)


def downgrade() -> None:
    tables = _tables()
    if "notify_requests" in tables:
        op.drop_table("notify_requests")
    if "notify_topics" in tables:
        op.drop_table("notify_topics")
