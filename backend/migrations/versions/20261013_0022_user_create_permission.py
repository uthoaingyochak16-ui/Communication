"""Replace the obsolete all-account permission with account creation only.

Revision ID: 20261013_0022
Revises: 20261012_0021
"""
from alembic import op
import sqlalchemy as sa


revision = "20261013_0022"
down_revision = "20261012_0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The old permission referred to a section that no longer exists and also
    # bundled unrelated account-edit/reset powers. Remove it from every role.
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission = 'users.manage'"))
    # Existing Admin roles get the newly separated create-account action by
    # default. Super Admin is included for a complete stored permission set.
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission)
        SELECT r.id, 'users.create'
        FROM roles r
        WHERE r.key IN ('admin', 'super_admin')
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.role_id = r.id AND rp.permission = 'users.create'
          )
    """))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission = 'users.create'"))
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission)
        SELECT r.id, 'users.manage'
        FROM roles r
        WHERE r.key IN ('admin', 'super_admin')
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.role_id = r.id AND rp.permission = 'users.manage'
          )
    """))
