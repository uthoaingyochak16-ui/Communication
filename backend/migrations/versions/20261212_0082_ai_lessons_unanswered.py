"""AI agent: what the team taught it (ai_lessons) and the questions it could not answer (ai_unanswered).

ADDITIVE ONLY — two new tables. No existing table, column or row is changed.

Revision ID: 20261212_0082
Revises: 20261211_0081
"""
from alembic import op
import sqlalchemy as sa


revision = "20261212_0082"
down_revision = "20261211_0081"
branch_labels = None
depends_on = None

BigID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    tables = _tables()
    if "ai_lessons" not in tables:
        op.create_table(
            "ai_lessons",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("situation", sa.Text(), nullable=False),
            sa.Column("instruction", sa.Text(), nullable=False, server_default=""),
            sa.Column("reply", sa.Text(), nullable=False, server_default=""),
            sa.Column("wrong_reply", sa.Text(), nullable=False, server_default=""),
            sa.Column("scope", sa.String(length=10), nullable=False, server_default="inbox"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("source_log_id", BigID, nullable=True),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )
    if "ix_ai_lessons_deleted_at" not in _indexes("ai_lessons"):
        op.create_index("ix_ai_lessons_deleted_at", "ai_lessons", ["deleted_at"])

    if "ai_unanswered" not in tables:
        op.create_table(
            "ai_unanswered",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("question", sa.Text(), nullable=False),
            sa.Column("norm", sa.String(length=300), nullable=False, unique=True),
            sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(length=10), nullable=False, server_default="open"),
            sa.Column("reason", sa.String(length=40), nullable=False, server_default=""),
            sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="SET NULL"), nullable=True),
            sa.Column("channel", sa.String(length=20), nullable=False, server_default=""),
            sa.Column("agent_reply", sa.Text(), nullable=False, server_default=""),
            sa.Column("qa_id", sa.Integer(), sa.ForeignKey("social_qa.id", ondelete="SET NULL"), nullable=True),
            sa.Column("answered_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("answered_at", sa.DateTime(), nullable=True),
            sa.Column("first_at", sa.DateTime(), nullable=True),
            sa.Column("last_at", sa.DateTime(), nullable=True),
        )
    have = _indexes("ai_unanswered")
    if "ix_ai_unanswered_status" not in have:
        op.create_index("ix_ai_unanswered_status", "ai_unanswered", ["status"])
    if "ix_ai_unanswered_last_at" not in have:
        op.create_index("ix_ai_unanswered_last_at", "ai_unanswered", ["last_at"])


def downgrade() -> None:
    tables = _tables()
    for table in ("ai_unanswered", "ai_lessons"):
        if table in tables:
            op.drop_table(table)
