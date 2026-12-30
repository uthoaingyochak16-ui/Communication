"""Covering indexes for the per-page look-ups of Guest Profile / Tasks lists, so
PostgreSQL answers them from the index alone (no random reads into the huge
tables): last assignment per guest, programme count per guest, follow-up stage."""
import sqlalchemy as sa
from alembic import op

revision = "20261001_0018"
down_revision = "20261001_0017"
branch_labels = None
depends_on = None

PG = [
    ("ix_tasks_customer_assign_cover", "tasks",
     "(customer_id, assigned_at DESC, created_at DESC) INCLUDE (assigned_to) WHERE assigned_at IS NOT NULL"),
    ("ix_followups_customer_cover", "customer_followups",
     "(customer_id, updated_at DESC) INCLUDE (stage, assigned_to, created_at)"),
    ("ix_payments_project_status_reg", "payments", "(project_id, status, registration_id)"),
]


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if bind.dialect.name != "postgresql":
        if "payments" in tables:
            op.execute("CREATE INDEX IF NOT EXISTS ix_payments_project_status_reg ON payments (project_id, status, registration_id)")
        return
    for name, table, spec in PG:
        if table in tables:
            op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} {spec}")


def downgrade() -> None:
    for name, _t, _s in PG:
        op.execute(f"DROP INDEX IF EXISTS {name}")
