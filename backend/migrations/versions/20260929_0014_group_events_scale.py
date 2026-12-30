"""Group-wise events, payment return origin, and indexes for 1M guests.

* projects.group_id      — NULL = global event, else only that group's members
* payments.return_base   — web-app origin to send the visitor back to
* b-tree indexes on every hot filter/sort column (tasks, customers,
  registrations, follow-ups, call logs, notifications)
* PostgreSQL: pg_trgm GIN indexes so "contains" search stays fast at 1M rows
  (skipped quietly if the extension cannot be created).
"""
import sqlalchemy as sa
from alembic import op

revision = "20260929_0014"
down_revision = "20260928_0013"
branch_labels = None
depends_on = None

BTREE = [
    ("ix_tasks_assigned_status_created", "tasks", "assigned_to, status, created_at"),
    ("ix_tasks_status_created", "tasks", "status, created_at"),
    ("ix_tasks_created_at", "tasks", "created_at"),
    ("ix_tasks_project_id", "tasks", "project_id"),
    ("ix_tasks_registration_id", "tasks", "registration_id"),
    ("ix_tasks_customer_assigned", "tasks", "customer_id, assigned_at"),
    ("ix_tasks_followup_id", "tasks", "followup_id"),
    ("ix_tasks_created_by", "tasks", "created_by"),
    ("ix_tasks_due_date", "tasks", "due_date"),
    ("ix_customers_updated_at", "customers", "updated_at"),
    ("ix_customers_created_at", "customers", "created_at"),
    ("ix_customers_stage", "customers", "stage"),
    ("ix_registrations_customer_id", "registrations", "customer_id"),
    ("ix_registrations_project_created", "registrations", "project_id, created_at"),
    ("ix_registrations_created_at", "registrations", "created_at"),
    ("ix_customer_followups_customer", "customer_followups", "customer_id, updated_at"),
    ("ix_customer_followups_assigned", "customer_followups", "assigned_to, scheduled_at"),
    ("ix_call_logs_task_id", "call_logs", "task_id"),
    ("ix_call_logs_customer_id", "call_logs", "customer_id"),
    ("ix_call_logs_executive_created", "call_logs", "executive_id, created_at"),
    ("ix_notifications_user_read", "notifications", "user_id, is_read, created_at"),
    ("ix_communication_logs_task", "communication_logs", "task_id"),
    ("ix_communication_logs_customer", "communication_logs", "customer_id"),
    ("ix_customer_communications_exec", "customer_communications", "executive_id, communication_at"),
    ("ix_customer_communications_customer", "customer_communications", "customer_id"),
]

TRGM = [
    ("ix_customers_name_trgm", "customers", "full_name"),
    ("ix_customers_mobile_trgm", "customers", "mobile"),
    ("ix_customers_email_trgm", "customers", "email"),
    ("ix_customers_location_trgm", "customers", "location"),
    ("ix_tasks_title_trgm", "tasks", "title"),
]


def _cols(insp, table):
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    if "group_id" not in _cols(insp, "projects"):
        op.add_column("projects", sa.Column("group_id", sa.String(), nullable=True))
    op.execute("CREATE INDEX IF NOT EXISTS ix_projects_group_id ON projects (group_id)")
    if "return_base" not in _cols(insp, "payments"):
        op.add_column("payments", sa.Column("return_base", sa.String(), nullable=True, server_default=""))

    for name, table, cols in BTREE:
        if table in tables and all(c.strip() in _cols(insp, table) for c in cols.split(",")):
            op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")

    if bind.dialect.name == "postgresql":
        try:
            with bind.begin_nested():
                bind.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        except Exception:  # managed DB without the extension → plain b-tree only
            return
        for name, table, col in TRGM:
            if table in tables:
                op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} USING gin ({col} gin_trgm_ops)")


def downgrade() -> None:
    bind = op.get_bind()
    for name, _t, _c in TRGM + BTREE:
        op.execute(f"DROP INDEX IF EXISTS {name}")
    insp = sa.inspect(bind)
    if "return_base" in _cols(insp, "payments"):
        op.drop_column("payments", "return_base")
    if "group_id" in _cols(insp, "projects"):
        op.execute("DROP INDEX IF EXISTS ix_projects_group_id")
        op.drop_column("projects", "group_id")
