"""কল ম্যানেজমেন্ট: AI summary of a call recording (call_records.ai_summary).

Additive and idempotent: one nullable JSON column; nothing existing is changed.

Revision ID: 20270103_0103
Revises: 20270102_0102
"""
from alembic import op
import sqlalchemy as sa


revision = "20270103_0103"
down_revision = "20270102_0102"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {item["name"] for item in inspector.get_columns(table)}


def upgrade() -> None:
    columns = _columns("call_records")
    if columns and "ai_summary" not in columns:
        op.add_column("call_records", sa.Column("ai_summary", sa.JSON(), nullable=True))


def downgrade() -> None:
    if "ai_summary" in _columns("call_records"):
        with op.batch_alter_table("call_records") as batch:
            batch.drop_column("ai_summary")
