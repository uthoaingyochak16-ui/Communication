"""Billion-row readiness: 64-bit ids, O(1) event counters, prefix indexes.

* INTEGER → BIGINT for the ids (and their foreign keys) of every table that
  grows with guests (tasks, registrations, follow-ups, call logs, messages …).
  INTEGER tops out at 2 147 483 647 rows.
* projects.registration_total — running registration count (backfilled once).
* varchar_pattern_ops indexes so phone / e-mail / name *prefix* search is an
  index range scan at any size.
PostgreSQL only for the type changes (SQLite INTEGER is already 64-bit).
"""
import sqlalchemy as sa
from alembic import op

revision = "20260929_0015"
down_revision = "20260929_0014"
branch_labels = None
depends_on = None

BIG_COLUMNS = {
    "tasks": ["id", "registration_id", "followup_id", "root_task_id"],
    "registrations": ["id"],
    "payments": ["id", "registration_id"],
    "customer_followups": ["id"],
    "call_logs": ["id", "task_id"],
    "communication_logs": ["id", "task_id"],
    "customer_communications": ["id"],
    "notifications": ["id"],
    "chat_messages": ["id"],
    "group_messages": ["id"],
    "social_messages": ["id"],
    "social_contacts": ["task_id"],
    "archived_leads": ["id"],
    "executive_activity_logs": ["id"],
    "agent_audit_log": ["id"],
}

PATTERN = [
    ("ix_customers_mobile_prefix", "customers", "mobile varchar_pattern_ops"),
    ("ix_customers_email_prefix", "customers", "lower(email) varchar_pattern_ops"),
    ("ix_customers_name_prefix", "customers", "lower(full_name) varchar_pattern_ops"),
    ("ix_customers_updated_id", "customers", "updated_at, id"),
    ("ix_tasks_created_id", "tasks", "created_at, id"),
    ("ix_tasks_assigned_created_id", "tasks", "assigned_to, created_at, id"),
    ("ix_registrations_project_created_id", "registrations", "project_id, created_at, id"),
    ("ix_customer_followups_sched_id", "customer_followups", "scheduled_at, id"),
]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    if "registration_total" not in {c["name"] for c in insp.get_columns("projects")}:
        op.add_column("projects", sa.Column("registration_total", sa.BigInteger(), nullable=False, server_default="0"))
    op.execute(
        "UPDATE projects SET registration_total = "
        "(SELECT count(*) FROM registrations r WHERE r.project_id = projects.id)"
    )
    if bind.dialect.name != "postgresql":
        return
    for table, cols in BIG_COLUMNS.items():
        if table not in tables:
            continue
        existing = {c["name"]: c for c in insp.get_columns(table)}
        todo = [c for c in cols if c in existing and not isinstance(existing[c]["type"], sa.BigInteger)]
        if todo:
            op.execute(f"ALTER TABLE {table} " + ", ".join(f"ALTER COLUMN {c} TYPE BIGINT" for c in todo))
        if "id" in todo:
            seq = bind.exec_driver_sql(f"SELECT pg_get_serial_sequence('{table}', 'id')").scalar()
            if seq:
                op.execute(f"ALTER SEQUENCE {seq} AS BIGINT MAXVALUE 9223372036854775807")
    for name, table, expr in PATTERN:
        if table in tables:
            op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({expr})")


def downgrade() -> None:
    for name, _t, _e in PATTERN:
        op.execute(f"DROP INDEX IF EXISTS {name}")
    op.drop_column("projects", "registration_total")
