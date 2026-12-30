"""Who saw a daily report first / who gave the feedback (and when).

Revision ID: 20261105_0045
Revises: 20261104_0044
"""
from alembic import op
import sqlalchemy as sa


revision = "20261105_0045"
down_revision = "20261104_0044"
branch_labels = None
depends_on = None

COLUMNS = (
    ("seen_by", sa.String()),
    ("seen_at", sa.DateTime()),
    ("feedback_by", sa.String()),
    ("feedback_at", sa.DateTime()),
)


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("daily_reports")}
    for name, kind in COLUMNS:
        if name not in have:
            op.add_column("daily_reports", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COLUMNS):
        op.drop_column("daily_reports", name)
