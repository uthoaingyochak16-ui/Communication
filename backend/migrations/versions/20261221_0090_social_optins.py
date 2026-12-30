"""সোশ্যাল ইনবক্স: অতিথির অনুমতি (opt-in) — খবর জানানোর জন্য অতিথির নিজের সম্মতি, মেয়াদসহ (app/social_optin.py).

ADDITIVE ONLY — one new table social_optins (one row per conversation). No existing table, column or row is changed.
Idempotent: the table / index is created only when it is not there yet. Downgrade drops only this table.

Revision ID: 20261221_0090
Revises: 20261219_0089
"""
from alembic import op
import sqlalchemy as sa


revision = "20261221_0090"
down_revision = "20261219_0089"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if "social_optins" in _tables():
        return
    op.create_table(
        "social_optins",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="asked"),
        sa.Column("asks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("asked_at", sa.DateTime(), nullable=True),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("explained", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_answer", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("contact_id", name="uq_social_optin_contact"),
    )
    op.create_index("ix_social_optins_status", "social_optins", ["status"])


def downgrade() -> None:
    if "social_optins" not in _tables():
        return
    op.drop_index("ix_social_optins_status", table_name="social_optins")
    op.drop_table("social_optins")
