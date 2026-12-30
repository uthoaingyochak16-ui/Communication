"""Every stored time becomes Dhaka local time (UTC+6).

Until now the PostgreSQL session ran in UTC, so the automatic timestamps
(created_at, updated_at, completed_at … written with datetime.utcnow() or an
aware Dhaka time) were saved as UTC, while the times people type (due dates,
follow-up dates, event dates …) were saved as Dhaka time. The browser shows
every time as local time, so the automatic ones looked 6 hours late and
"today" filters mixed the two.

From now on the session runs in Asia/Dhaka (database.py) and the code writes
models.bd_now(). This moves the old UTC timestamps forward by 6 hours; the
columns that already hold Dhaka time are left alone. SQLite is not touched
(it always stored the Dhaka wall-clock time).

Revision ID: 20261106_0046
Revises: 20261105_0045
"""
from alembic import op
import sqlalchemy as sa


revision = "20261106_0046"
down_revision = "20261105_0045"
branch_labels = None
depends_on = None

# columns that already hold Dhaka local time (typed by people, or written as
# Dhaka time by the code) — not shifted
ALREADY_DHAKA = {
    "tasks": {"due_date", "first_following_date", "next_following_date"},
    "projects": {"event_date"},
    "registrations": {"program_date"},
    "guest_program_entries": {"program_date"},
    "customers": {"first_following_date", "next_following_date"},
    "customer_followups": {"scheduled_at"},
    "communication_logs": {"first_following_date", "next_following_date"},
    "customer_communications": {"follow_up_date"},
    "reports": {"report_date"},
    "daily_reports": {"report_date", "seen_at", "feedback_at"},
    "banners": {"starts_at", "ends_at"},
    "call_logs": {"started_at", "ended_at"},
    "workflow_runs": {"heartbeat_at", "finished_at"},
    "workflow_run_recipients": {"sent_at"},
    "agent_actions": {"reviewed_at", "expires_at"},
}
SKIP_TABLES = {"alembic_version"}


def _columns(bind):
    rows = bind.execute(sa.text(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND data_type = 'timestamp without time zone'"
    )).all()
    out: dict[str, list[str]] = {}
    for table, column in rows:
        if table in SKIP_TABLES or column in ALREADY_DHAKA.get(table, set()):
            continue
        out.setdefault(table, []).append(column)
    return out


def _shift(hours: int) -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table, columns in sorted(_columns(bind).items()):
        sets = ", ".join(f'"{c}" = "{c}" + interval \'{hours} hours\'' for c in columns)
        op.execute(f'UPDATE "{table}" SET {sets}')


def upgrade() -> None:
    _shift(6)


def downgrade() -> None:
    _shift(-6)
