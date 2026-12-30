"""Table for the summary that replaces a guest chat's old messages (app/chat_compact.py; user, 23 Dec 2026).
Additive, idempotent. It lives in the schema "chat" with the messages (0118).

Downgrade drops the summaries: the messages they replaced are only in call_recordings/chat_archive.

Revision ID: 20270119_0119
Revises: 20270118_0118
"""
from alembic import op
import sqlalchemy as sa


revision = "20270119_0119"
down_revision = "20270118_0118"
branch_labels = None
depends_on = None

TABLE = "social_chat_summaries"


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(TABLE) and not (
            bind.dialect.name == "postgresql" and sa.inspect(bind).has_table(TABLE, schema="chat")):
        op.create_table(TABLE,
                        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"),
                                  primary_key=True, autoincrement=False),
                        sa.Column("text", sa.Text(), nullable=False),
                        sa.Column("messages", sa.Integer(), nullable=False, server_default="0"),
                        sa.Column("since", sa.DateTime()), sa.Column("upto", sa.DateTime()),
                        sa.Column("updated_at", sa.DateTime()))
    if bind.dialect.name == "postgresql" and TABLE in sa.inspect(bind).get_table_names(schema="public"):
        op.execute(f"ALTER TABLE public.{TABLE} SET SCHEMA chat")


def downgrade() -> None:
    op.drop_table(TABLE)
