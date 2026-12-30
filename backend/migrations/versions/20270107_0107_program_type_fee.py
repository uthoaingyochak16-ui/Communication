"""Guest program entries: program type + fee (guest profile → Programs tab; program-wise sheets).

* guest_program_entries.program_type  String(80), NOT NULL, server default ''  (a value of the পরামর্শ / Suggestion list)
* guest_program_entries.fee           Integer, nullable                        (taka)
* index on program_type for the sheet list

Existing rows keep '' / NULL. Additive and idempotent; working downgrade.

Revision ID: 20270107_0107
Revises: 20270106_0106
"""
from alembic import op
import sqlalchemy as sa


revision = "20270107_0107"
down_revision = "20270106_0106"
branch_labels = None
depends_on = None

TABLE = "guest_program_entries"
INDEX = "ix_guest_program_entries_program_type"


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(TABLE)}


def _indexes() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return set()
    return {i["name"] for i in insp.get_indexes(TABLE)}


def upgrade() -> None:
    cols = _columns()
    if not cols:
        return
    if "program_type" not in cols:
        op.add_column(TABLE, sa.Column("program_type", sa.String(80), nullable=False, server_default=""))
    if "fee" not in cols:
        op.add_column(TABLE, sa.Column("fee", sa.Integer(), nullable=True))
    if INDEX not in _indexes():
        op.create_index(INDEX, TABLE, ["program_type"])


def downgrade() -> None:
    if INDEX in _indexes():
        op.drop_index(INDEX, table_name=TABLE)
    cols = _columns()
    with op.batch_alter_table(TABLE) as batch:
        if "fee" in cols:
            batch.drop_column("fee")
        if "program_type" in cols:
            batch.drop_column("program_type")
