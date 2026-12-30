"""কল ম্যানেজমেন্ট: cost, rate, note and disposition on every softphone call (call_records).

ADDITIVE ONLY — six new nullable columns + one index on call_records. No existing column or row is changed.
Rates, the monthly budget and per-person monthly limits live in app_settings rows (call_rates, call_limits).
Idempotent: a column / index is added only when it is not there yet.

Revision ID: 20261219_0089
Revises: 20261218_0088
"""
from alembic import op
import sqlalchemy as sa


revision = "20261219_0089"
down_revision = "20261218_0088"
branch_labels = None
depends_on = None

COLUMNS = (
    ("billable_seconds", sa.Integer()),
    ("rate_per_min", sa.Float()),
    ("rate_name", sa.String(length=120)),
    ("cost", sa.Float()),
    ("disposition", sa.String(length=40)),
    ("note", sa.Text()),
)


def _columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("call_records")}


def _indexes() -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("call_records")}


def upgrade() -> None:
    if "call_records" not in sa.inspect(op.get_bind()).get_table_names():
        return
    have = _columns()
    for name, type_ in COLUMNS:
        if name not in have:
            op.add_column("call_records", sa.Column(name, type_, nullable=True))
    if "ix_call_records_status" not in _indexes():
        op.create_index("ix_call_records_status", "call_records", ["status"])


def downgrade() -> None:
    if "call_records" not in sa.inspect(op.get_bind()).get_table_names():
        return
    if "ix_call_records_status" in _indexes():
        op.drop_index("ix_call_records_status", table_name="call_records")
    have = _columns()
    with op.batch_alter_table("call_records") as batch:
        for name, _type in reversed(COLUMNS):
            if name in have:
                batch.drop_column(name)
