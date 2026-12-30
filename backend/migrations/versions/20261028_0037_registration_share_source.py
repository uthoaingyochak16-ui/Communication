"""Remember registrations that must not create a duplicate lead task.

Revision ID: 20261028_0037
Revises: 20261027_0036
"""
from alembic import op
import sqlalchemy as sa

revision = "20261028_0037"
down_revision = "20261027_0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "registrations",
        sa.Column("suppress_lead_task", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("registrations", "suppress_lead_task")
