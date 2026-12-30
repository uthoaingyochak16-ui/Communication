"""Add explicit per-user sheet access grants.

Revision ID: 20261014_0023
Revises: 20261013_0022
"""

from alembic import op
import sqlalchemy as sa


revision = "20261014_0023"
down_revision = "20261013_0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    registration_columns = {column["name"] for column in inspector.get_columns("registrations")}
    if "updated_at" not in registration_columns:
        op.add_column("registrations", sa.Column("updated_at", sa.DateTime(), nullable=True))
        op.execute("UPDATE registrations SET updated_at = created_at WHERE updated_at IS NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_registrations_updated_at ON registrations (updated_at)")
    if "sheet_access" not in tables:
        op.create_table(
            "sheet_access",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.String(), nullable=False),
            sa.Column("project_id", sa.String(), nullable=False),
            sa.Column("can_edit", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("granted_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["granted_by"], ["users.id"], ondelete="SET NULL"),
            sa.UniqueConstraint("user_id", "project_id", name="uq_sheet_access_user_project"),
        )
    op.execute("CREATE INDEX IF NOT EXISTS ix_sheet_access_user_id ON sheet_access (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_sheet_access_project_id ON sheet_access (project_id)")


def downgrade() -> None:
    op.drop_table("sheet_access")
    op.drop_index("ix_registrations_updated_at", table_name="registrations")
    op.drop_column("registrations", "updated_at")
