"""Allow group-scoped permission grants on individual memberships.

Revision ID: 20261016_0025
Revises: 20261015_0024
"""

from alembic import op
import sqlalchemy as sa


revision = "20261016_0025"
down_revision = "20261015_0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_member_permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("permission", sa.String(), nullable=False),
        sa.Column("granted_by", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["group_id", "user_id"],
            ["group_members.group_id", "group_members.user_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("group_id", "user_id", "permission", name="uq_group_member_permission"),
    )
    op.create_index("ix_group_member_permissions_group_id", "group_member_permissions", ["group_id"])
    op.create_index("ix_group_member_permissions_user_id", "group_member_permissions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_group_member_permissions_user_id", table_name="group_member_permissions")
    op.drop_index("ix_group_member_permissions_group_id", table_name="group_member_permissions")
    op.drop_table("group_member_permissions")
