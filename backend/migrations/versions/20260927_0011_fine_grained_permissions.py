"""Fine-grained permissions: guests.delete, tasks.assign, tasks.delete,
sheets.edit, sheets.export (given to the default group-admin role, like the
new defaults). events.delete / api_keys.manage stay with legacy admins and the
Super Admin until someone grants them from the Permission page."""
import sqlalchemy as sa
from alembic import op


revision = "20260927_0011"
down_revision = "20260927_0010"
branch_labels = None
depends_on = None

ADMIN_EXTRA = ["guests.delete", "tasks.assign", "tasks.delete", "sheets.edit", "sheets.export"]


def upgrade() -> None:
    bind = op.get_bind()
    if "roles" not in sa.inspect(bind).get_table_names():
        return
    row = bind.execute(sa.text("SELECT id FROM roles WHERE key = 'admin'")).first()
    if row is None:
        return
    have = {r[0] for r in bind.execute(sa.text("SELECT permission FROM role_permissions WHERE role_id = :r"), {"r": row[0]})}
    for perm in ADMIN_EXTRA:
        if perm not in have:
            bind.execute(sa.text("INSERT INTO role_permissions (role_id, permission) VALUES (:r, :p)"), {"r": row[0], "p": perm})


def downgrade() -> None:
    pass
