"""Guest program entries: session number (সেশন নং) — Programs tab form and the program-type sheets.

* guest_program_entries.session_no  Integer, nullable

0107 (program_type, fee) was already applied on the live database before this column was added, so it gets its own
revision. Additive and idempotent; working downgrade.

Revision ID: 20270108_0108
Revises: 20270107_0107
"""
from alembic import op
import sqlalchemy as sa


revision = "20270108_0108"
down_revision = "20270107_0107"
branch_labels = None
depends_on = None

TABLE = "guest_program_entries"


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    cols = _columns()
    if cols and "session_no" not in cols:
        op.add_column(TABLE, sa.Column("session_no", sa.Integer(), nullable=True))


def downgrade() -> None:
    if "session_no" in _columns():
        with op.batch_alter_table(TABLE) as batch:
            batch.drop_column("session_no")
