"""call_number_tags: a staff member's tags on a phone number of the call list (Recents, user 22 Dec 2026).

Additive and idempotent (created only when missing); working downgrade (drops only this table).

Revision ID: 20270115_0115
Revises: 20270114_0114
"""
from alembic import op
import sqlalchemy as sa


revision = "20270115_0115"
down_revision = "20270114_0114"
branch_labels = None
depends_on = None

TABLE = "call_number_tags"


def upgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("phone_key", sa.String(40), nullable=False),
        sa.Column("label", sa.String(40), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("phone_key", "label", "created_by", name="uq_call_number_tag"),
    )
    op.create_index("ix_call_number_tags_phone_key", TABLE, ["phone_key"])
    op.create_index("ix_call_number_tags_created_by", TABLE, ["created_by"])


def downgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table(TABLE)
