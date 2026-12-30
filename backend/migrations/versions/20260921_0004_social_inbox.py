"""Messenger / WhatsApp inbox: contacts (leads) and messages."""
from alembic import op
import sqlalchemy as sa

revision = "20260921_0004"
down_revision = "20260921_0003"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "social_contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel", sa.String(), nullable=False),
        sa.Column("external_id", sa.String(), nullable=False),
        sa.Column("profile_name", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("phone", sa.String(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("bot_paused", sa.Boolean(), nullable=True),
        sa.Column("bot_state", sa.JSON(), nullable=True),
        sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(), nullable=True),
        sa.Column("last_message_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("channel", "external_id", name="uq_social_contact_channel_external"),
    )
    op.create_index("ix_social_contacts_channel", "social_contacts", ["channel"])
    op.create_index("ix_social_contacts_phone", "social_contacts", ["phone"])
    op.create_index("ix_social_contacts_status", "social_contacts", ["status"])
    op.create_index("ix_social_contacts_last_message_at", "social_contacts", ["last_message_at"])
    op.create_table(
        "social_messages",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("sender", sa.String(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("provider_message_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("sent_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("provider_message_id", name="uq_social_messages_provider_message_id"),
    )
    op.create_index("ix_social_messages_contact_id", "social_messages", ["contact_id"])
    op.create_index("ix_social_messages_created_at", "social_messages", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_social_messages_created_at", table_name="social_messages")
    op.drop_index("ix_social_messages_contact_id", table_name="social_messages")
    op.drop_table("social_messages")
    op.drop_index("ix_social_contacts_last_message_at", table_name="social_contacts")
    op.drop_index("ix_social_contacts_status", table_name="social_contacts")
    op.drop_index("ix_social_contacts_phone", table_name="social_contacts")
    op.drop_index("ix_social_contacts_channel", table_name="social_contacts")
    op.drop_table("social_contacts")
