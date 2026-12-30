"""Full (uncropped) image URLs + registration device id (duplicate guard)."""
import sqlalchemy as sa
from alembic import op


revision = "20260928_0013"
down_revision = "20260927_0012"
branch_labels = None
depends_on = None

COLUMNS = [
    ("users", "profile_image_original_url"),
    ("customers", "profile_image_original_url"),
    ("groups", "image_original_url"),
]


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table, column in COLUMNS:
        if column not in {c["name"] for c in insp.get_columns(table)}:
            op.add_column(table, sa.Column(column, sa.String(), nullable=True, server_default=""))
    if "device_id" not in {c["name"] for c in insp.get_columns("registrations")}:
        op.add_column("registrations", sa.Column("device_id", sa.String(), nullable=True))
        op.create_index("ix_registrations_device_id", "registrations", ["device_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "device_id" in {c["name"] for c in insp.get_columns("registrations")}:
        op.drop_index("ix_registrations_device_id", table_name="registrations")
        op.drop_column("registrations", "device_id")
    for table, column in COLUMNS:
        if column in {c["name"] for c in insp.get_columns(table)}:
            op.drop_column(table, column)
