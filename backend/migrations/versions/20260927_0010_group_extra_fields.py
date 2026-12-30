"""Custom extra detail fields on groups (group details page)."""
import sqlalchemy as sa
from alembic import op


revision = "20260927_0010"
down_revision = "20260926_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("groups")}
    if "extra_fields" not in columns:
        op.add_column("groups", sa.Column("extra_fields", sa.JSON(), nullable=True))


def downgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("groups")}
    if "extra_fields" in columns:
        op.drop_column("groups", "extra_fields")
