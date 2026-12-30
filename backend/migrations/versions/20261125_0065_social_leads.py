"""Social Inbox: lead entries (one per guest per day) and the guest's personal details.

Revision ID: 20261125_0065
Revises: 20261124_0064
"""
from alembic import op
import sqlalchemy as sa


revision = "20261125_0065"
down_revision = "20261124_0064"
branch_labels = None
depends_on = None

BIG = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.add_column("social_contacts", sa.Column("profile", sa.JSON(), nullable=True))
    op.create_table(
        "social_leads",
        sa.Column("id", BIG, primary_key=True),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=True),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("channel", sa.String(length=20), nullable=True),
        sa.Column("channel_id", sa.String(length=32), sa.ForeignKey("social_channels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("channel_name", sa.String(length=160), nullable=True),
        sa.Column("source", sa.JSON(), nullable=True),
        sa.Column("data", sa.JSON(), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("task_id", BIG, sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("contact_id", "lead_date", name="uq_social_lead_contact_day"),
    )
    op.create_index("ix_social_leads_contact_id", "social_leads", ["contact_id"])
    op.create_index("ix_social_leads_lead_date", "social_leads", ["lead_date"])
    op.create_index("ix_social_leads_phone", "social_leads", ["phone"])
    op.create_index("ix_social_leads_created_at", "social_leads", ["created_at"])


def downgrade() -> None:
    op.drop_table("social_leads")
    op.drop_column("social_contacts", "profile")
