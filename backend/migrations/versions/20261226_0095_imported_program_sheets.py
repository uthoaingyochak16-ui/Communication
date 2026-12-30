"""Standalone spreadsheets imported into Programs → Sheets.

Revision ID: 20261226_0095
Revises: 20261225_0094
"""
from alembic import op
import sqlalchemy as sa


revision = "20261226_0095"
down_revision = "20261225_0094"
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
        op.create_table(
            "imported_program_sheets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("group_id", sa.String(), nullable=True),
            sa.Column("columns", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("rows", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("source_url", sa.Text(), nullable=True),
            sa.Column("imported_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
            sa.Column("synced_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
            sa.ForeignKeyConstraint(["imported_by"], ["users.id"], ondelete="SET NULL"),
        )
    if "group_id" not in _columns("imported_program_sheets"):
        op.add_column("imported_program_sheets", sa.Column("group_id", sa.String(), nullable=True))
    if "ix_imported_program_sheets_group_id" not in _indexes("imported_program_sheets"):
        op.create_index("ix_imported_program_sheets_group_id", "imported_program_sheets", ["group_id"])


def downgrade() -> None:
    if "imported_program_sheets" in _tables():
        op.drop_table("imported_program_sheets")
