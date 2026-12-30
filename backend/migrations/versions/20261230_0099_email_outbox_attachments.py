"""Persist attachments for queued Hermes emails.

Revision ID: 20261230_0099
Revises: 20261229_0098
"""
from alembic import op
import sqlalchemy as sa


revision = "20261230_0099"
down_revision = "20261229_0098"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if "email_outbox" not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns("email_outbox")}


def upgrade() -> None:
    if not _columns():
        return
    if "attachments" not in _columns():
        op.add_column("email_outbox", sa.Column("attachments", sa.JSON(), nullable=True))


def downgrade() -> None:
    if "attachments" in _columns():
        op.drop_column("email_outbox", "attachments")
