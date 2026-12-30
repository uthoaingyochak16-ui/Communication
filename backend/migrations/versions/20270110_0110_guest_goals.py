"""guest_goals table (user, 14 Dec 2026).

Made for goals on a guest's progress card (profile → Program tab). The user had that card removed the same day, so
the app no longer reads or writes this table — but the live database was already migrated to this revision, so the
file must stay (removing it stops the backend: "the database is at revision 20270110_0110, which this code does not
have"). Never remove a migration that has reached the live database.

* new table guest_goals: id, customer_id (FK customers, cascade), title, target_date, done_at, removed_at,
  created_by (FK users, set null), created_at

Additive and idempotent (skips when the table exists); working downgrade (drops only this new table).

Revision ID: 20270110_0110
Revises: 20270109_0109
"""
from alembic import op
import sqlalchemy as sa


revision = "20270110_0110"
down_revision = "20270109_0109"
branch_labels = None
depends_on = None

TABLE = "guest_goals"


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if TABLE in _tables():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False, server_default=""),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        sa.Column("removed_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_guest_goals_customer_id", TABLE, ["customer_id"])


def downgrade() -> None:
    if TABLE not in _tables():
        return
    op.drop_index("ix_guest_goals_customer_id", table_name=TABLE)
    op.drop_table(TABLE)
