"""দৈনিক রিপোর্ট: the owner may edit a submitted report (manual or 12:00am auto) — when / who last edited it.

ADDITIVE ONLY — two nullable columns on daily_reports: edited_at, edited_by. No existing row is changed.
Idempotent: each column is added only when it is not there yet. Downgrade removes only these two columns.

Revision ID: 20261224_0093
Revises: 20261223_0092
"""
from alembic import op
import sqlalchemy as sa


revision = "20261224_0093"
down_revision = "20261223_0092"
branch_labels = None
depends_on = None

COLUMNS = (("edited_at", sa.DateTime()), ("edited_by", sa.String()))


def _cols() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("daily_reports")}


def upgrade() -> None:
    have = _cols()
    for name, type_ in COLUMNS:
        if name not in have:
            op.add_column("daily_reports", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    have = _cols()
    drop = [name for name, _t in COLUMNS if name in have]
    if drop:
        with op.batch_alter_table("daily_reports") as batch:
            for name in drop:
                batch.drop_column(name)
