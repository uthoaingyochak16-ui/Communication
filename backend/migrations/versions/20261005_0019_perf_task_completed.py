"""Index for "tasks completed by each communicator in a period" (performance
points / leaderboard / dashboard): answered from the index instead of reading
every task of that communicator."""
import sqlalchemy as sa
from alembic import op

revision = "20261005_0019"
down_revision = "20261001_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "tasks" not in set(sa.inspect(bind).get_table_names()):
        return
    if bind.dialect.name == "postgresql":
        op.execute("CREATE INDEX IF NOT EXISTS ix_tasks_assigned_completed ON tasks (assigned_to, completed_at) "
                   "WHERE status = 'completed'")
    else:
        op.execute("CREATE INDEX IF NOT EXISTS ix_tasks_assigned_completed ON tasks (assigned_to, status, completed_at)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_tasks_assigned_completed")
