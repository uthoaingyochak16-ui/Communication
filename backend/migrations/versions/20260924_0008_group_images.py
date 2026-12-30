"""Add profile images to groups."""
import sqlalchemy as sa
from alembic import op


revision = "20260924_0008"
down_revision = "20260923_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("groups")}
    if "image_url" not in columns:
        op.add_column("groups", sa.Column("image_url", sa.String(), nullable=False, server_default=""))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("groups")}
    if "image_url" in columns:
        op.drop_column("groups", "image_url")