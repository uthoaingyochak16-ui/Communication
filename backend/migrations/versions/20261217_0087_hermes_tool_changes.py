"""Hermes agent: the audit of the tool switches (AI এজেন্ট → Hermes এজেন্ট → টুল) — who switched which tool on / off.

ADDITIVE ONLY — one new table. No existing table, column or row is changed.
(First written into 20261216_0086 after that one was already applied on the live database, so it never ran there and
the টুল page failed with "relation hermes_tool_changes does not exist". It belongs here.)

Revision ID: 20261217_0087
Revises: 20261216_0086
"""
from alembic import op
import sqlalchemy as sa


revision = "20261217_0087"
down_revision = "20261216_0086"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "hermes_tool_changes" not in insp.get_table_names():
        op.create_table(
            "hermes_tool_changes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tool", sa.String(length=60), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("harmful", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("changed_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    if "ix_hermes_tool_changes_created_at" not in {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("hermes_tool_changes")}:
        op.create_index("ix_hermes_tool_changes_created_at", "hermes_tool_changes", ["created_at"])


def downgrade() -> None:
    if "hermes_tool_changes" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("hermes_tool_changes")
