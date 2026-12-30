"""Pending review for over-limit program registrations.

Revision ID: 20261225_0094
Revises: 20261224_0093
"""
from alembic import op
import sqlalchemy as sa


revision = "20261225_0094"
down_revision = "20261224_0093"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "registrations" in _tables() and "device_review_pending" not in _columns("registrations"):
        op.add_column(
            "registrations",
            sa.Column("device_review_pending", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "registration_device_approvals" not in _tables():
        op.create_table(
            "registration_device_approvals",
            sa.Column("project_id", sa.String(), nullable=False),
            sa.Column("device_id", sa.String(), nullable=False),
            sa.Column("approved_by", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.current_timestamp()),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("project_id", "device_id", name="pk_registration_device_approvals"),
        )


def downgrade() -> None:
    if "registration_device_approvals" in _tables():
        op.drop_table("registration_device_approvals")
    if "registrations" in _tables() and "device_review_pending" in _columns("registrations"):
        with op.batch_alter_table("registrations") as batch:
            batch.drop_column("device_review_pending")
