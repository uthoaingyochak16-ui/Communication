"""Social Inbox AI log: token counts of each reply.

ADDITIVE ONLY — one new nullable column. No existing row is changed.

  social_ai_logs  usage (JSON: calls, input, output, cache_read, cache_write; NULL = no AI call)

Revision ID: 20261214_0084
Revises: 20261213_0083
"""
from alembic import op
import sqlalchemy as sa


revision = "20261214_0084"
down_revision = "20261213_0083"
branch_labels = None
depends_on = None

TABLE = "social_ai_logs"
COLUMN = "usage"


def _has_column() -> bool:
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        return True  # nothing to change on a database without the table
    return COLUMN in {c["name"] for c in inspector.get_columns(TABLE)}


def upgrade() -> None:
    if not _has_column():
        op.add_column(TABLE, sa.Column(COLUMN, sa.JSON(), nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if TABLE in inspector.get_table_names() and COLUMN in {c["name"] for c in inspector.get_columns(TABLE)}:
        with op.batch_alter_table(TABLE) as batch:
            batch.drop_column(COLUMN)
