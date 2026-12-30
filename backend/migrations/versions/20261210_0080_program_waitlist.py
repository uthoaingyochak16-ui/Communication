"""Guests waiting for a program that is not on the program list yet (told when one that fits comes).

ADDITIVE ONLY — one new table.

Revision ID: 20261210_0080
Revises: 20261209_0079
"""
from alembic import op
import sqlalchemy as sa


revision = "20261210_0080"
down_revision = "20261209_0079"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "program_waitlist" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "program_waitlist",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("district", sa.String(length=60), nullable=True),
        sa.Column("keywords", sa.String(length=300), nullable=True),
        sa.Column("date_from", sa.Date(), nullable=True),
        sa.Column("date_to", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("notified_at", sa.DateTime(), nullable=True),
        sa.Column("notified_program", sa.String(length=300), nullable=True),
        sa.Column("sent_in_chat", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_program_waitlist_contact_id", "program_waitlist", ["contact_id"])
    op.create_index("ix_program_waitlist_notified_at", "program_waitlist", ["notified_at"])


def downgrade() -> None:
    op.drop_table("program_waitlist")
