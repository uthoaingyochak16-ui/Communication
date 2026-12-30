"""The "users" role (data-entry users) no longer sees guest profiles by
default: guests.view / guests.view_all / guests.manage are taken off once.
A Super Admin can give them back in Roles (or per person in a group).

Revision ID: 20261114_0054
Revises: 20261113_0053
"""
from alembic import op


revision = "20261114_0054"
down_revision = "20261113_0053"
branch_labels = None
depends_on = None

PERMS = "('guests.view', 'guests.view_all', 'guests.manage')"


def upgrade() -> None:
    op.execute(f"DELETE FROM role_permissions WHERE permission IN {PERMS} "
               "AND role_id IN (SELECT id FROM roles WHERE key = 'users')")


def downgrade() -> None:
    for perm in ("guests.view", "guests.view_all", "guests.manage"):
        op.execute(f"INSERT INTO role_permissions (role_id, permission) SELECT id, '{perm}' FROM roles WHERE key = 'users'")
