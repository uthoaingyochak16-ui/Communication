"""Hermes agent (ai-agent/): mode changes (audit), replies / drafts, tool calls, token usage per day, daily reports.

ADDITIVE ONLY — five new tables. APPLIED ON THE LIVE DATABASE (2026-11-20): never edit this file again — a change
goes in a new migration (this rule was broken once: see 20261217_0087). No existing table, column or row is changed.

Revision ID: 20261216_0086
Revises: 20261215_0085
"""
from alembic import op
import sqlalchemy as sa


revision = "20261216_0086"
down_revision = "20261215_0085"
branch_labels = None
depends_on = None

BigID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
TABLES = ("hermes_mode_changes", "hermes_runs", "hermes_tool_calls", "hermes_usage_daily", "hermes_reports")


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def _index(table: str, name: str, cols: list[str]) -> None:
    if name not in _indexes(table):
        op.create_index(name, table, cols)


def upgrade() -> None:
    tables = _tables()
    if "hermes_mode_changes" not in tables:
        op.create_table(
            "hermes_mode_changes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("old_mode", sa.String(length=10), nullable=False, server_default=""),
            sa.Column("new_mode", sa.String(length=10), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("emergency", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("changed_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    _index("hermes_mode_changes", "ix_hermes_mode_changes_created_at", ["created_at"])

    if "hermes_runs" not in tables:
        op.create_table(
            "hermes_runs",
            sa.Column("id", BigID, primary_key=True),
            sa.Column("kind", sa.String(length=10), nullable=False),  # draft | auto | eval | analysis | report
            sa.Column("status", sa.String(length=12), nullable=False),  # draft | sent | fallback | dropped | error | ok
            sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="SET NULL"), nullable=True),
            sa.Column("inbound_message_id", BigID, nullable=True),
            sa.Column("question", sa.Text(), nullable=False, server_default=""),
            sa.Column("reply", sa.Text(), nullable=False, server_default=""),
            sa.Column("error", sa.Text(), nullable=False, server_default=""),
            sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("feedback", sa.String(length=4), nullable=True),  # good | bad
            sa.Column("feedback_note", sa.Text(), nullable=False, server_default=""),
            sa.Column("feedback_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("asked_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    _index("hermes_runs", "ix_hermes_runs_created_at", ["created_at"])
    _index("hermes_runs", "ix_hermes_runs_contact_id", ["contact_id"])

    if "hermes_tool_calls" not in tables:
        op.create_table(
            "hermes_tool_calls",
            sa.Column("id", BigID, primary_key=True),
            sa.Column("tool", sa.String(length=40), nullable=False),
            sa.Column("actor", sa.String(length=60), nullable=False, server_default=""),  # guest:12 | staff:<id> | cron
            sa.Column("args", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(length=10), nullable=False),  # ok | refused | error
            sa.Column("detail", sa.Text(), nullable=False, server_default=""),
            sa.Column("rows", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    _index("hermes_tool_calls", "ix_hermes_tool_calls_created_at", ["created_at"])

    if "hermes_usage_daily" not in tables:
        op.create_table(
            "hermes_usage_daily",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("day", sa.String(length=10), nullable=False, unique=True),  # YYYY-MM-DD (BD)
            sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("models", sa.JSON(), nullable=True),
        )

    if "hermes_reports" not in tables:
        op.create_table(
            "hermes_reports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("day", sa.String(length=10), nullable=False, unique=True),  # idempotency key = the date
            sa.Column("status", sa.String(length=10), nullable=False),  # sent | failed
            sa.Column("recipients", sa.JSON(), nullable=True),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("error", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )



def downgrade() -> None:
    tables = _tables()
    for table in reversed(TABLES):
        if table in tables:
            op.drop_table(table)
