"""Variable freshness in minutes + an AI-section access rule on partner keys (user, 14 Dec 2026).

* knowledge_variables.fresh_minutes (nullable int): how long a value stays right, in minutes (the form offers
  minute / hour / day / month). Empty = the old fresh_hours (hours); fresh_hours is kept in step for old readers.
* api_keys.ai_access (nullable JSON): what an outside AI agent with this key may do in the AI section —
  {target: {"ops": [read|create|update|delete], "ids": "all" | [ids]}} (ai_section_api.py).

Additive and idempotent (each column only when missing); working downgrade (drops only these two columns).

Revision ID: 20270111_0111
Revises: 20270110_0110
"""
from alembic import op
import sqlalchemy as sa


revision = "20270111_0111"
down_revision = "20270110_0110"
branch_labels = None
depends_on = None

COLUMNS = (("knowledge_variables", "fresh_minutes", sa.Integer()), ("api_keys", "ai_access", sa.JSON()))


def _has(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return True  # nothing to change on a database without the table
    return column in {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    for table, column, kind in COLUMNS:
        if not _has(table, column):
            op.add_column(table, sa.Column(column, kind, nullable=True))


def downgrade() -> None:
    for table, column, _kind in COLUMNS:
        inspector = sa.inspect(op.get_bind())
        if table in inspector.get_table_names() and column in {c["name"] for c in inspector.get_columns(table)}:
            with op.batch_alter_table(table) as batch:
                batch.drop_column(column)
