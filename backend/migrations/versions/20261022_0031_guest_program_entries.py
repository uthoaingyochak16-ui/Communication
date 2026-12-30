"""Programs added to a guest's profile by hand (Programs tab).

Revision ID: 20261022_0031
Revises: 20261021_0030
"""
from alembic import op
import sqlalchemy as sa

revision = "20261022_0031"
down_revision = "20261021_0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guest_program_entries",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("program_name", sa.String(), nullable=False, server_default=""),
        sa.Column("program_date", sa.DateTime(), nullable=True),
        sa.Column("attended", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("attend_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_guest_program_entries_customer_id", "guest_program_entries", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_guest_program_entries_customer_id", table_name="guest_program_entries")
    op.drop_table("guest_program_entries")
