"""When each person last opened each side-menu section (nav badges).

Revision ID: 20261111_0051
Revises: 20261110_0050
"""
from alembic import op
import sqlalchemy as sa


revision = "20261111_0051"
down_revision = "20261110_0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "nav_seen" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "nav_seen",
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("section", sa.String(32), primary_key=True),
        sa.Column("seen_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("nav_seen")
