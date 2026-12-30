"""Knowledge sheets: tables of structured knowledge (named, typed columns + rows), edited like a spreadsheet.

ADDITIVE ONLY — two new tables; nothing existing is changed.

Revision ID: 20261205_0075
Revises: 20261204_0074
"""
from alembic import op
import sqlalchemy as sa


revision = "20261205_0075"
down_revision = "20261204_0074"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    tables = _tables()
    if "knowledge_sheets" not in tables:
        op.create_table(
            "knowledge_sheets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("slug", sa.String(60), nullable=False, unique=True),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("category", sa.String(60), server_default=""),
            sa.Column("columns", sa.JSON(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("review_days", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )
    if "knowledge_sheet_rows" not in tables:
        op.create_table(
            "knowledge_sheet_rows",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("knowledge_sheets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_knowledge_sheet_rows_sheet_id", "knowledge_sheet_rows", ["sheet_id"])
        op.create_index("ix_knowledge_sheet_rows_deleted_at", "knowledge_sheet_rows", ["deleted_at"])


def downgrade() -> None:
    tables = _tables()
    if "knowledge_sheet_rows" in tables:
        op.drop_table("knowledge_sheet_rows")
    if "knowledge_sheets" in tables:
        op.drop_table("knowledge_sheets")
