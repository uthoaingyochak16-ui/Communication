"""AI model usage per hour / person / model / work (user, 20 Dec 2026: "kon user kon model use korcha koto tuku,
kokhon koto ... graph akare").

* ai_model_usage: counts only (calls, failed, tokens) — never what was asked or answered; written by app/ai_usage.py.

Additive and idempotent (the table and its indexes only when missing); working downgrade (drops only this table).

Revision ID: 20270113_0113
Revises: 20270112_0112
"""
from alembic import op
import sqlalchemy as sa


revision = "20270113_0113"
down_revision = "20270112_0112"
branch_labels = None
depends_on = None

TABLE = "ai_model_usage"


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if TABLE not in inspector.get_table_names():
        op.create_table(
            TABLE,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("k", sa.String(255), nullable=False, unique=True),
            sa.Column("hour", sa.String(13), nullable=False),
            sa.Column("user_id", sa.String(40), nullable=False, server_default=""),
            sa.Column("provider", sa.String(30), nullable=False, server_default=""),
            sa.Column("model", sa.String(120), nullable=False, server_default=""),
            sa.Column("feature", sa.String(16), nullable=False, server_default=""),
            sa.Column("task", sa.String(20), nullable=False, server_default=""),
            sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("input_tokens", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("cache_read", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("cache_write", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
    indexes = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(TABLE)}
    for column in ("hour", "user_id"):
        name = f"ix_{TABLE}_{column}"
        if name not in indexes:
            op.create_index(name, TABLE, [column])


def downgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table(TABLE)
