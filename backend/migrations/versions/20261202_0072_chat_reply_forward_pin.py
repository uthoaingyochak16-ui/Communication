"""Chat + Social Inbox: reply to a message, forwarded copies, pinned messages, pinned chats.

Revision ID: 20261202_0072
Revises: 20261201_0071
"""
from alembic import op
import sqlalchemy as sa


revision = "20261202_0072"
down_revision = "20261201_0071"
branch_labels = None
depends_on = None

BIG = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
MESSAGE_TABLES = ("chat_messages", "group_messages", "social_messages")


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    for table in MESSAGE_TABLES:
        have = _columns(table)
        if "reply_to_id" not in have:
            op.add_column(table, sa.Column("reply_to_id", BIG, nullable=True))
        if "forwarded" not in have:
            op.add_column(table, sa.Column("forwarded", sa.Boolean(), nullable=False, server_default=sa.false()))
        if "pinned_at" not in have:
            op.add_column(table, sa.Column("pinned_at", sa.DateTime(), nullable=True))
        if "pinned_by" not in have:
            op.add_column(table, sa.Column("pinned_by", sa.String(), nullable=True))
    have = _columns("social_contacts")
    if "pinned_at" not in have:
        op.add_column("social_contacts", sa.Column("pinned_at", sa.DateTime(), nullable=True))
    if "pinned_by" not in have:
        op.add_column("social_contacts", sa.Column("pinned_by", sa.String(), nullable=True))
    if "chat_pins" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "chat_pins",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(10), nullable=False),
            sa.Column("ref_id", sa.String(64), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("user_id", "kind", "ref_id", name="uq_chat_pin"),
        )
        op.create_index("ix_chat_pins_user_id", "chat_pins", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_chat_pins_user_id", table_name="chat_pins")
    op.drop_table("chat_pins")
    for column in ("pinned_by", "pinned_at"):
        op.drop_column("social_contacts", column)
    for table in MESSAGE_TABLES:
        for column in ("pinned_by", "pinned_at", "forwarded", "reply_to_id"):
            op.drop_column(table, column)
