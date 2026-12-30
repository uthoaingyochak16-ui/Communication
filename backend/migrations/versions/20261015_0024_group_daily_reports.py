"""Scope daily reports to the reporter's group.

Revision ID: 20261015_0024
Revises: 20261014_0023
"""

from alembic import op
import sqlalchemy as sa


revision = "20261015_0024"
down_revision = "20261014_0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("daily_reports", sa.Column("group_id", sa.String(), nullable=True))
    op.create_index("ix_daily_reports_group_id", "daily_reports", ["group_id"])
    op.create_foreign_key(
        "fk_daily_reports_group_id_groups",
        "daily_reports",
        "groups",
        ["group_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(
        """
        UPDATE daily_reports AS report
        SET group_id = (
            SELECT member.group_id
            FROM group_members AS member
            WHERE member.user_id = report.executive_id
            ORDER BY member.created_at, member.group_id
            LIMIT 1
        )
        WHERE EXISTS (
            SELECT 1 FROM group_members AS member
            WHERE member.user_id = report.executive_id
        )
        """
    )


def downgrade() -> None:
    op.drop_constraint("fk_daily_reports_group_id_groups", "daily_reports", type_="foreignkey")
    op.drop_index("ix_daily_reports_group_id", table_name="daily_reports")
    op.drop_column("daily_reports", "group_id")
