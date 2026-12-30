"""Track which imported-sheet rows have already been sent to Tasks.

Revision ID: 20261228_0097
Revises: 20261227_0096
"""
from alembic import op
import sqlalchemy as sa


revision = "20261228_0097"
down_revision = "20261227_0096"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "imported_program_sheets" not in _tables():
        return
    if "sent_rows" not in _columns("imported_program_sheets"):
        op.add_column(
            "imported_program_sheets",
            sa.Column("sent_rows", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )


def downgrade() -> None:
    if "imported_program_sheets" in _tables() and "sent_rows" in _columns("imported_program_sheets"):
        with op.batch_alter_table("imported_program_sheets") as batch:
            batch.drop_column("sent_rows")
