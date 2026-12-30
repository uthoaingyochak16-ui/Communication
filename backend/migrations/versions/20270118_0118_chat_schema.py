"""Chat history gets its own PostgreSQL schema "chat" (user, 23 Dec 2026), next to "ai" (0117). Tables are MOVED: rows,
indexes, sequences and foreign keys stay as they are; the app finds them through its search_path (app/database.py).

The staff's saved AI chats + AI memory were rows of app_settings: they move to their own table ai_saved_chats.
Guest contacts and profiles stay in public (they are people, not history).
Idempotent; SQLite has no schemas, there only the table is made and the rows move. Downgrade puts everything back.

Revision ID: 20270118_0118
Revises: 20270117_0117
"""
from alembic import op
import sqlalchemy as sa


revision = "20270118_0118"
down_revision = "20270117_0117"
branch_labels = None
depends_on = None

TABLES = ("social_messages", "social_ai_logs",  # guests
          "chat_conversations", "chat_messages", "chat_pins",  # staff
          "group_messages", "group_message_reads", "broadcast_messages", "broadcast_message_reads",
          "ai_saved_chats", "agent_conversations", "hermes_runs")  # with the AI
OURS = " OR ".join(rf"key LIKE 'ai\_chat\_{kind}\_%' ESCAPE '\'" for kind in ("index", "conv", "memory"))


def _move(source: str, target: str) -> None:
    there = set(sa.inspect(op.get_bind()).get_table_names(schema=source))
    for name in TABLES:
        if name in there:
            op.execute(f"ALTER TABLE {source}.{name} SET SCHEMA {target}")


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("ai_saved_chats"):
        op.create_table("ai_saved_chats", sa.Column("key", sa.String(), primary_key=True),
                        sa.Column("value", sa.Text(), nullable=False), sa.Column("updated_at", sa.DateTime()))
    op.execute("INSERT INTO ai_saved_chats (key, value, updated_at) SELECT key, COALESCE(value, ''), updated_at "
                         f"FROM app_settings WHERE ({OURS}) AND key NOT IN (SELECT key FROM ai_saved_chats)")
    op.execute(f"DELETE FROM app_settings WHERE {OURS}")
    if bind.dialect.name == "postgresql":
        op.execute("CREATE SCHEMA IF NOT EXISTS chat")
        _move("public", "chat")


def downgrade() -> None:
    bind = op.get_bind()
    op.execute("INSERT INTO app_settings (key, label, category, is_secret, value, updated_at) "
                         "SELECT key, 'AI chat', 'ai', false, value, updated_at FROM ai_saved_chats")
    op.drop_table("ai_saved_chats")
    if bind.dialect.name == "postgresql":
        _move("chat", "public")
        op.execute("DROP SCHEMA IF EXISTS chat")  # without CASCADE: refuses while anything is still inside
