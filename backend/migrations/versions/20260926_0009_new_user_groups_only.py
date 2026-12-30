"""New users see only Groups + Settings.

- adds the `groups.view` permission to every role that could already see the
  User List (so nobody loses the Groups page);
- the baseline `new_user` role becomes: settings.view + groups.view
  (no AI chat widget, no Chat, no User List).
"""
import uuid

import sqlalchemy as sa
from alembic import op


revision = "20260926_0009"
down_revision = "20260924_0008"
branch_labels = None
depends_on = None

NEW_USER_PERMS = {"settings.view", "groups.view"}


def _id_type_is_int(bind) -> bool:
    cols = {c["name"]: c for c in sa.inspect(bind).get_columns("role_permissions")}
    return "INT" in str(cols["id"]["type"]).upper()


def upgrade() -> None:
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if "roles" not in tables or "role_permissions" not in tables:
        return
    int_ids = _id_type_is_int(bind)

    def add(role_id, perm):
        if int_ids:
            bind.execute(sa.text("INSERT INTO role_permissions (role_id, permission) VALUES (:r, :p)"), {"r": role_id, "p": perm})
        else:
            bind.execute(
                sa.text("INSERT INTO role_permissions (id, role_id, permission) VALUES (:i, :r, :p)"),
                {"i": str(uuid.uuid4()), "r": role_id, "p": perm},
            )

    roles = bind.execute(sa.text("SELECT id, key FROM roles")).mappings().all()
    for role in roles:
        perms = {
            row[0]
            for row in bind.execute(
                sa.text("SELECT permission FROM role_permissions WHERE role_id = :r"), {"r": role["id"]}
            )
        }
        if role["key"] == "new_user":
            for perm in perms - NEW_USER_PERMS:
                bind.execute(
                    sa.text("DELETE FROM role_permissions WHERE role_id = :r AND permission = :p"),
                    {"r": role["id"], "p": perm},
                )
            for perm in NEW_USER_PERMS - perms:
                add(role["id"], perm)
        elif "user_list.view" in perms and "groups.view" not in perms:
            add(role["id"], "groups.view")


def downgrade() -> None:
    # Permission data migration; nothing structural to undo.
    pass
