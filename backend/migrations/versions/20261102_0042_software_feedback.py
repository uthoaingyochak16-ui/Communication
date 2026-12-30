"""Software feedback threads and Super Admin replies.

Revision ID: 20261102_0042
Revises: 20261101_0041
"""
from alembic import op
import sqlalchemy as sa


revision = "20261102_0042"
down_revision = "20261101_0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "software_feedbacks",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(), nullable=False, server_default="feedback"),
        sa.Column("subject", sa.String(), nullable=False, server_default=""),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=False, server_default=""),
        sa.Column("replied_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("replied_at", sa.DateTime(), nullable=True),
        sa.Column("super_admin_read_at", sa.DateTime(), nullable=True),
        sa.Column("user_read_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_software_feedbacks_user_id", "software_feedbacks", ["user_id"])
    op.create_index("ix_software_feedbacks_created_at", "software_feedbacks", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_software_feedbacks_created_at", table_name="software_feedbacks")
    op.drop_index("ix_software_feedbacks_user_id", table_name="software_feedbacks")
    op.drop_table("software_feedbacks")
