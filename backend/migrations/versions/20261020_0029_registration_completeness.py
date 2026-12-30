"""Per-event duplicate check and incomplete (unpaid) registrations.

* registrations.complete — False while a paid registration is unpaid; such a
  row stays in the event's list but has no lead task until it is paid.
* registrations.mobile_key / email_key — normalized contacts, indexed per
  event, for the instant duplicate check.
* projects.helpline_number — shown to guests with every registration alert.
* drops the duplicate-lead marker added in 20261019_0028 (duplicates are now
  stopped at the form instead of being stored).

Revision ID: 20261020_0029
Revises: 20261019_0028
"""
from alembic import op
import sqlalchemy as sa

from app import contact_keys

revision = "20261020_0029"
down_revision = "20261019_0028"
branch_labels = None
depends_on = None

_BATCH = 5000


def _backfill_registration_keys(connection) -> None:
    registrations = sa.table(
        "registrations",
        sa.column("id", sa.BigInteger()),
        sa.column("data", sa.JSON()),
        sa.column("mobile_key", sa.String()),
        sa.column("email_key", sa.String()),
    )
    update = (
        registrations.update()
        .where(registrations.c.id == sa.bindparam("row_id"))
        .values(mobile_key=sa.bindparam("mk"), email_key=sa.bindparam("ek"))
    )
    last_id = 0
    while True:
        rows = connection.execute(
            sa.select(registrations.c.id, registrations.c.data)
            .where(registrations.c.id > last_id)
            .order_by(registrations.c.id)
            .limit(_BATCH)
        ).all()
        if not rows:
            return
        connection.execute(update, [
            {
                "row_id": row.id,
                "mk": contact_keys.phone_key((row.data or {}).get("mobile")) or None,
                "ek": contact_keys.email_key((row.data or {}).get("email")) or None,
            }
            for row in rows
        ])
        last_id = rows[-1].id


def upgrade() -> None:
    op.drop_constraint("fk_tasks_duplicate_of_task_id", "tasks", type_="foreignkey")
    op.drop_column("tasks", "duplicate_pending")
    op.drop_column("tasks", "duplicate_of_task_id")

    op.add_column("projects", sa.Column("helpline_number", sa.String(), nullable=False, server_default=""))
    op.add_column("registrations", sa.Column("complete", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("registrations", sa.Column("mobile_key", sa.String(), nullable=True))
    op.add_column("registrations", sa.Column("email_key", sa.String(), nullable=True))

    connection = op.get_bind()
    connection.execute(sa.text("UPDATE projects SET helpline_number = :h"), {"h": contact_keys.DEFAULT_HELPLINE})
    # paid events: a registration without a successful payment is incomplete
    connection.execute(sa.text(
        "UPDATE registrations SET complete = :no WHERE project_id IN ("
        "  SELECT id FROM projects WHERE enable_payment = :yes AND payment_amount > 0"
        ") AND NOT EXISTS ("
        "  SELECT 1 FROM payments WHERE payments.registration_id = registrations.id AND payments.status = 'success'"
        ")"
    ), {"no": False, "yes": True})
    _backfill_registration_keys(connection)
    op.create_index("ix_registrations_project_mobile_key", "registrations", ["project_id", "mobile_key"])
    op.create_index("ix_registrations_project_email_key", "registrations", ["project_id", "email_key"])


def downgrade() -> None:
    op.drop_index("ix_registrations_project_email_key", table_name="registrations")
    op.drop_index("ix_registrations_project_mobile_key", table_name="registrations")
    op.drop_column("registrations", "email_key")
    op.drop_column("registrations", "mobile_key")
    op.drop_column("registrations", "complete")
    op.drop_column("projects", "helpline_number")
    op.add_column("tasks", sa.Column("duplicate_of_task_id", sa.BigInteger(), nullable=True))
    op.add_column("tasks", sa.Column("duplicate_pending", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_foreign_key(
        "fk_tasks_duplicate_of_task_id", "tasks", "tasks", ["duplicate_of_task_id"], ["id"], ondelete="SET NULL",
    )
