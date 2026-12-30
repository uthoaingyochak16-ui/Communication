"""Snapshot the event run date on each registration.

Revision ID: 20261101_0041
Revises: 20261031_0040
"""
from alembic import op
import sqlalchemy as sa

revision = "20261101_0041"
down_revision = "20261031_0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("registrations", sa.Column("program_date", sa.DateTime(), nullable=True))
    # Best available value for legacy history. From this migration onward every
    # new registration receives its own immutable snapshot in application code.
    op.execute(
        """
        UPDATE registrations
        SET program_date = (
            SELECT projects.event_date FROM projects
            WHERE projects.id = registrations.project_id
        )
        WHERE program_date IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("registrations", "program_date")
