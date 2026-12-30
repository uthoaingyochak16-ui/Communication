"""দৈনিক রিপোর্ট: server-side draft, 12:00am auto-submit and absent days (app/report_autosubmit.py).

ADDITIVE ONLY — one nullable column daily_reports.submit_kind (manual | auto | absent; existing rows = manual through
the server default) and one new table daily_report_drafts. No existing row is changed. Idempotent: the column / table /
index is added only when it is not there yet. Downgrade removes only these.

Revision ID: 20261223_0092
Revises: 20261222_0091
"""
from alembic import op
import sqlalchemy as sa


revision = "20261223_0092"
down_revision = "20261222_0091"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def upgrade() -> None:
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("daily_reports")}
    if "submit_kind" not in cols:
        op.add_column("daily_reports", sa.Column("submit_kind", sa.String(length=10), nullable=True, server_default="manual"))
    if "daily_report_drafts" not in set(insp.get_table_names()):
        op.create_table(
            "daily_report_drafts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("day", sa.String(length=10), nullable=False),
            sa.Column("group_id", sa.String(), nullable=True),
            sa.Column("data", sa.JSON(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("user_id", "day", name="uq_daily_report_draft_user_day"),
        )
        op.create_index("ix_daily_report_drafts_day", "daily_report_drafts", ["day"])


def downgrade() -> None:
    insp = _inspector()
    if "daily_report_drafts" in set(insp.get_table_names()):
        op.drop_index("ix_daily_report_drafts_day", table_name="daily_report_drafts")
        op.drop_table("daily_report_drafts")
    if "submit_kind" in {c["name"] for c in insp.get_columns("daily_reports")}:
        with op.batch_alter_table("daily_reports") as batch:
            batch.drop_column("submit_kind")
