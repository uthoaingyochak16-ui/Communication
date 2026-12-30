"""Daily report: when the report's owner saw the admin feedback (daily_reports.feedback_seen_at).

Additive and idempotent: one nullable DateTime column; nothing existing is changed.

Revision ID: 20270104_0104
Revises: 20270103_0103
"""
from alembic import op
import sqlalchemy as sa


revision = "20270104_0104"
down_revision = "20270103_0103"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    have = _columns("daily_reports")
    if have and "feedback_seen_at" not in have:
        op.add_column("daily_reports", sa.Column("feedback_seen_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    if "feedback_seen_at" in _columns("daily_reports"):
        op.drop_column("daily_reports", "feedback_seen_at")
