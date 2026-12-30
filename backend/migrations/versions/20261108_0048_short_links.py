"""Short registration links (/s/<code>).

Revision ID: 20261108_0048
Revises: 20261107_0047
"""
from alembic import op
import sqlalchemy as sa


revision = "20261108_0048"
down_revision = "20261107_0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "short_links" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "short_links",
        sa.Column("code", sa.String(16), primary_key=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("suppress_lead_task", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("project_id", "created_by", "suppress_lead_task", name="uq_short_link_owner"),
    )
    op.create_index("ix_short_links_project_id", "short_links", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_short_links_project_id", table_name="short_links")
    op.drop_table("short_links")
