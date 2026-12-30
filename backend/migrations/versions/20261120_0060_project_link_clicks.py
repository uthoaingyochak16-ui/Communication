"""Unique device counts for program-link visits.

Revision ID: 20261120_0060
Revises: 20261119_0059
"""
from alembic import op
import sqlalchemy as sa


revision = "20261120_0060"
down_revision = "20261119_0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "project_link_clicks" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "project_link_clicks",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_id", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "device_id", name="uq_project_link_click_device"),
    )
    op.create_index("ix_project_link_clicks_project_id", "project_link_clicks", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_project_link_clicks_project_id", table_name="project_link_clicks")
    op.drop_table("project_link_clicks")
