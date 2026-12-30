"""Lead edit / follow-up form edit / lead merge.

ADDITIVE ONLY — one new nullable column and one new table. No existing row is changed.

  tasks.completed_by   who filled the follow-up form (only they may edit it later; NULL on old rows)
  lead_merges          one row per merged lead: which lead went into which, by whom, and a copy of
                       both leads' data before the merge (audit; the merged lead is hidden by it)

Revision ID: 20261215_0085
Revises: 20261214_0084
"""
from alembic import op
import sqlalchemy as sa


revision = "20261215_0085"
down_revision = "20261214_0084"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def upgrade() -> None:
    inspector = _inspector()
    tables = inspector.get_table_names()
    if "tasks" in tables and "completed_by" not in {c["name"] for c in inspector.get_columns("tasks")}:
        op.add_column("tasks", sa.Column("completed_by", sa.String(), nullable=True))
    if "lead_merges" not in tables:
        op.create_table(
            "lead_merges",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_lead", sa.String(40), nullable=False),
            sa.Column("target_lead", sa.String(40), nullable=False),
            sa.Column("merged_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("merged_at", sa.DateTime(), nullable=True),
            sa.Column("source_data", sa.JSON(), nullable=True),
            sa.Column("target_data_before", sa.JSON(), nullable=True),
        )
        op.create_index("ix_lead_merges_customer_id", "lead_merges", ["customer_id"])


def downgrade() -> None:
    inspector = _inspector()
    tables = inspector.get_table_names()
    if "lead_merges" in tables:
        op.drop_index("ix_lead_merges_customer_id", table_name="lead_merges")
        op.drop_table("lead_merges")
    if "tasks" in tables and "completed_by" in {c["name"] for c in inspector.get_columns("tasks")}:
        with op.batch_alter_table("tasks") as batch:
            batch.drop_column("completed_by")
