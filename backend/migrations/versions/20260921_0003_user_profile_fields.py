"""Profile details for the User profile card: age, gender, address.

Idempotent: on a brand-new database revision 0001 already creates the columns.
"""
import sqlalchemy as sa
from alembic import op

revision = "20260921_0003"
down_revision = "20260920_0002"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("age", sa.Integer(), None),
    ("gender", sa.String(), ""),
    ("address", sa.String(), ""),
)


def upgrade() -> None:
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("users")}
    for name, type_, default in _COLUMNS:
        if name not in existing:
            op.add_column("users", sa.Column(name, type_, nullable=True, server_default=default))


def downgrade() -> None:
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("users")}
    with op.batch_alter_table("users") as batch:
        for name, _t, _d in _COLUMNS:
            if name in existing:
                batch.drop_column(name)
