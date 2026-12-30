"""Scheduled reminders and event-triggered internal automations.

Revision ID: 20261231_0100
Revises: 20261230_0099
"""
from alembic import op
import sqlalchemy as sa


revision = "20261231_0100"
down_revision = "20261230_0099"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    tables = _tables()
    id_type = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    if "reminder_automations" not in tables:
        op.create_table(
            "reminder_automations",
            sa.Column("id", id_type, primary_key=True, autoincrement=True),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("group_id", sa.String(), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=True),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("trigger_type", sa.String(length=20), nullable=False),
            sa.Column("trigger_config", sa.JSON(), nullable=False),
            sa.Column("action_type", sa.String(length=20), nullable=False),
            sa.Column("action_config", sa.JSON(), nullable=False),
            sa.Column("next_run_at", sa.DateTime(), nullable=True),
            sa.Column("last_event_id", id_type, nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
    if "reminder_automation_runs" not in tables:
        op.create_table(
            "reminder_automation_runs",
            sa.Column("id", id_type, primary_key=True, autoincrement=True),
            sa.Column("automation_id", id_type,
                      sa.ForeignKey("reminder_automations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dedupe_key", sa.String(length=160), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("triggered_at", sa.DateTime(), nullable=False),
            sa.Column("error", sa.Text(), nullable=True),
            sa.UniqueConstraint("automation_id", "dedupe_key", name="uq_reminder_automation_run"),
        )
    tables = _tables()
    indexes = {
        "reminder_automations": {
            "ix_reminder_automations_created_by": ["created_by"],
            "ix_reminder_automations_group_id": ["group_id"],
            "ix_reminder_automations_next_run_at": ["next_run_at"],
            "ix_reminder_automations_due": ["enabled", "next_run_at"],
        },
        "reminder_automation_runs": {
            "ix_reminder_automation_runs_automation_id": ["automation_id"],
        },
    }
    for table, wanted in indexes.items():
        if table in tables:
            have = _indexes(table)
            for name, columns in wanted.items():
                if name not in have:
                    op.create_index(name, table, columns)


def downgrade() -> None:
    tables = _tables()
    for table in ("reminder_automation_runs", "reminder_automations"):
        if table not in tables:
            continue
        for name in _indexes(table):
            op.drop_index(name, table_name=table)
        op.drop_table(table)
