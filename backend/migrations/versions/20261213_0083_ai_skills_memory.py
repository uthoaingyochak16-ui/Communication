"""AI agent: skills (procedures), memory (what staff answered), feedback on replies.

ADDITIVE ONLY — new columns with defaults / nullable. No existing row is changed.

  ai_lessons      kind (lesson | skill | memory), title, steps, source, status (active | pending)
  ai_unanswered   lesson_id (the skill / lesson that closed the question)
  social_ai_logs  feedback (good | bad), feedback_by

Revision ID: 20261213_0083
Revises: 20261212_0082
"""
from alembic import op
import sqlalchemy as sa


revision = "20261213_0083"
down_revision = "20261212_0082"
branch_labels = None
depends_on = None

NEW = {
    "ai_lessons": [
        sa.Column("kind", sa.String(length=10), nullable=False, server_default="lesson"),
        sa.Column("title", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("steps", sa.Text(), nullable=False, server_default=""),
        sa.Column("source", sa.String(length=20), nullable=False, server_default="manual"),
        sa.Column("status", sa.String(length=10), nullable=False, server_default="active"),
    ],
    "ai_unanswered": [sa.Column("lesson_id", sa.Integer(), nullable=True)],
    "social_ai_logs": [
        sa.Column("feedback", sa.String(length=10), nullable=True),
        sa.Column("feedback_by", sa.String(), nullable=True),
    ],
}


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table, columns in NEW.items():
        if table not in tables:
            continue
        have = _columns(table)
        for column in columns:
            if column.name not in have:
                op.add_column(table, column.copy())


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table, columns in NEW.items():
        if table not in tables:
            continue
        have = _columns(table)
        drop = [c.name for c in columns if c.name in have]
        if drop:
            with op.batch_alter_table(table) as batch:
                for name in drop:
                    batch.drop_column(name)
