"""call_records.held_at: since when the other person is kept waiting (live call board, user 22 Dec 2026).

Additive and idempotent (added only when missing); working downgrade (drops only this column).

Revision ID: 20270116_0116
Revises: 20270115_0115
"""
from alembic import op
import sqlalchemy as sa


revision = "20270116_0116"
down_revision = "20270115_0115"
branch_labels = None
depends_on = None


def _has() -> bool:
    return "held_at" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("call_records")}


def upgrade() -> None:
    if not _has():
        op.add_column("call_records", sa.Column("held_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    if _has():
        with op.batch_alter_table("call_records") as batch:
            batch.drop_column("held_at")
