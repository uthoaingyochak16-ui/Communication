"""A to Z for names: an ICU collation for Bangla + English with numbers in
number order ("কোর্স 3" before "কোর্স 11"), and indexes so name order stays fast.

The database runs on Alpine (musl), where the default collation sorts like C:
"Badal" < "Zara" < "adan". bn_natural sorts অ…হ, then A…Z ignoring case.

Revision ID: 20261113_0053
Revises: 20261112_0052
"""
from alembic import op


revision = "20261113_0053"
down_revision = "20261112_0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("CREATE COLLATION IF NOT EXISTS bn_natural (provider = icu, locale = 'bn-u-kn')")
    op.execute("CREATE INDEX IF NOT EXISTS ix_customers_name_bn ON customers (full_name COLLATE bn_natural, id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_name_bn ON users (name COLLATE bn_natural, id)")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_users_name_bn")
    op.execute("DROP INDEX IF EXISTS ix_customers_name_bn")
    op.execute("DROP COLLATION IF EXISTS bn_natural")
