"""Extra permissions for one person in ONE program of their group
(Group → member → "প্রোগ্রাম-ভিত্তিক অনুমতি"). Removed with the membership.

Revision ID: 20261115_0055
Revises: 20261114_0054
"""
from alembic import op
import sqlalchemy as sa


revision = "20261115_0055"
down_revision = "20261114_0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "project_member_permissions" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "project_member_permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.String(), nullable=False, index=True),
        sa.Column("user_id", sa.String(), nullable=False, index=True),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("permission", sa.String(), nullable=False),
        sa.Column("granted_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["group_id", "user_id"], ["group_members.group_id", "group_members.user_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("project_id", "user_id", "permission", name="uq_project_member_permission"),
    )


def downgrade() -> None:
    op.drop_table("project_member_permissions")
