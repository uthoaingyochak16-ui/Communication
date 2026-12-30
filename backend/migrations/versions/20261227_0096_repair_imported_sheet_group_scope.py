"""Repair the imported-sheet group scope on databases stamped before it existed.

Revision ID: 20261227_0096
Revises: 20261226_0095
"""
from alembic import op
import sqlalchemy as sa


revision = "20261227_0096"
down_revision = "20261226_0095"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if "imported_program_sheets" not in _tables():
        return
    if "group_id" not in _columns("imported_program_sheets"):
        op.add_column("imported_program_sheets", sa.Column("group_id", sa.String(), nullable=True))
    if "ix_imported_program_sheets_group_id" not in _indexes("imported_program_sheets"):
        op.create_index(
            "ix_imported_program_sheets_group_id",
            "imported_program_sheets",
            ["group_id"],
        )


def downgrade() -> None:
    # These are part of the schema defined by 20261226_0095; keep that schema intact.
    pass
