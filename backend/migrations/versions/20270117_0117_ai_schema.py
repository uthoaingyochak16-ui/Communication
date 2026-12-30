"""The AI's training data and memory get their own PostgreSQL schema "ai" (user, 23 Dec 2026: "ai er jonno alada
database"), so they can be backed up on their own (pg_dump -n ai). Tables are MOVED, not copied: rows, indexes, sequences
and foreign keys stay as they are. The app finds them through its search_path (app/database.SEARCH_PATH).

ai_unanswered stays in public: its rows point at the guests of this installation.
Idempotent (a table already moved is skipped); SQLite has no schemas, nothing to do. Downgrade moves them back.

Revision ID: 20270117_0117
Revises: 20270116_0116
"""
from alembic import op
import sqlalchemy as sa


revision = "20270117_0117"
down_revision = "20270116_0116"
branch_labels = None
depends_on = None

TABLES = ("social_knowledge_files", "social_qa", "knowledge_variables", "knowledge_changes", "knowledge_imports",
          "knowledge_saved_views", "knowledge_sheets", "knowledge_sheet_rows", "ai_lessons", "ai_embeddings")


def _move(source: str, target: str) -> None:
    there = set(sa.inspect(op.get_bind()).get_table_names(schema=source))
    for name in TABLES:
        if name in there:
            op.execute(f"ALTER TABLE {source}.{name} SET SCHEMA {target}")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("CREATE SCHEMA IF NOT EXISTS ai")
    _move("public", "ai")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    _move("ai", "public")
    op.execute("DROP SCHEMA IF EXISTS ai")  # without CASCADE: refuses while anything is still inside
