"""Route new leads to the guest's previous communicator.

Adds normalized phone / e-mail keys on customers (matched across events
whatever format the number was typed in) and the auto-assign marker on tasks.

Revision ID: 20261018_0027
Revises: 20261017_0026
"""
from alembic import op
import sqlalchemy as sa

from app import contact_keys

revision = "20261018_0027"
down_revision = "20261017_0026"
branch_labels = None
depends_on = None

_BATCH = 5000


def _backfill_customer_keys(connection) -> None:
    customers = sa.table(
        "customers",
        sa.column("id", sa.String()),
        sa.column("mobile", sa.String()),
        sa.column("email", sa.String()),
        sa.column("mobile_key", sa.String()),
        sa.column("email_key", sa.String()),
    )
    update = (
        customers.update()
        .where(customers.c.id == sa.bindparam("row_id"))
        .values(mobile_key=sa.bindparam("mk"), email_key=sa.bindparam("ek"))
    )
    last_id = ""
    while True:
        rows = connection.execute(
            sa.select(customers.c.id, customers.c.mobile, customers.c.email)
            .where(customers.c.id > last_id)
            .order_by(customers.c.id)
            .limit(_BATCH)
        ).all()
        if not rows:
            return
        connection.execute(update, [
            {
                "row_id": row.id,
                "mk": contact_keys.phone_key(row.mobile) or None,
                "ek": contact_keys.email_key(row.email) or None,
            }
            for row in rows
        ])
        last_id = rows[-1].id


def upgrade() -> None:
    op.add_column("customers", sa.Column("mobile_key", sa.String(), nullable=True))
    op.add_column("customers", sa.Column("email_key", sa.String(), nullable=True))
    op.add_column("tasks", sa.Column("auto_assigned", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("tasks", sa.Column("auto_assigned_from_task_id", sa.BigInteger(), nullable=True))
    op.add_column("tasks", sa.Column("auto_assign_source", sa.String(), nullable=False, server_default=""))
    _backfill_customer_keys(op.get_bind())
    op.create_index("ix_customers_mobile_key", "customers", ["mobile_key"])
    op.create_index("ix_customers_email_key", "customers", ["email_key"])


def downgrade() -> None:
    op.drop_index("ix_customers_email_key", table_name="customers")
    op.drop_index("ix_customers_mobile_key", table_name="customers")
    op.drop_column("tasks", "auto_assign_source")
    op.drop_column("tasks", "auto_assigned_from_task_id")
    op.drop_column("tasks", "auto_assigned")
    op.drop_column("customers", "email_key")
    op.drop_column("customers", "mobile_key")
