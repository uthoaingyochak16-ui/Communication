"""Many notes per program on a guest's Programs tab (user, 15 Dec 2026: "date er moto multi note").

* guest_program_notes: one row per note — guest, program (key = the tab row's name, lower case), text, writer, time;
  removing only sets deleted_at / deleted_by (nothing erased).

Additive and idempotent (the table and its indexes only when missing); working downgrade (drops only this table).

Revision ID: 20270112_0112
Revises: 20270111_0111
"""
from alembic import op
import sqlalchemy as sa


revision = "20270112_0112"
down_revision = "20270111_0111"
branch_labels = None
depends_on = None

TABLE = "guest_program_notes"


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        op.create_table(
            TABLE,
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
            sa.Column("program_key", sa.String(200), nullable=False, server_default=""),
            sa.Column("program_name", sa.String(200), nullable=False, server_default=""),
            sa.Column("text", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        )
    indexes = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(TABLE)}
    for column in ("customer_id", "program_key"):
        name = f"ix_{TABLE}_{column}"
        if name not in indexes:
            op.create_index(name, TABLE, [column])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if TABLE in inspector.get_table_names():
        indexes = {i["name"] for i in inspector.get_indexes(TABLE)}
        for column in ("customer_id", "program_key"):
            name = f"ix_{TABLE}_{column}"
            if name in indexes:
                op.drop_index(name, table_name=TABLE)
        op.drop_table(TABLE)
