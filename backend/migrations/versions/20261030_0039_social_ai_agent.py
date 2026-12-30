"""Social Inbox AI agent: sender attribution, Q&A knowledge base, workflow state, AI log.

`social_messages.sent_by` used to hold the staff user id; that column becomes
`sender_user_id`, and `sent_by` now says who wrote the message
("ai" / "user" / "customer").

Revision ID: 20261030_0039
Revises: 20261029_0038
"""
from alembic import op
import sqlalchemy as sa

revision = "20261030_0039"
down_revision = "20261029_0038"
branch_labels = None
depends_on = None


def _big():
    return sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    with op.batch_alter_table("social_messages") as batch:
        batch.alter_column("sent_by", new_column_name="sender_user_id")
    op.add_column("social_messages", sa.Column("sent_by", sa.String(12), nullable=True))
    op.execute(
        "UPDATE social_messages SET sent_by = "
        "CASE sender WHEN 'bot' THEN 'ai' WHEN 'agent' THEN 'user' ELSE 'customer' END"
    )
    op.create_index("ix_social_messages_sent_by", "social_messages", ["sent_by"])

    op.add_column("social_contacts", sa.Column("workflow_step", sa.String(60), nullable=True, server_default=""))
    op.add_column("social_contacts", sa.Column("workflow_failed_attempts", sa.Integer(), nullable=True, server_default="0"))
    op.add_column("social_contacts", sa.Column("workflow_completed", sa.Boolean(), nullable=True, server_default=sa.false()))
    op.add_column("social_contacts", sa.Column("workflow_bypassed", sa.Boolean(), nullable=True, server_default=sa.false()))
    op.add_column("social_contacts", sa.Column("workflow_data", sa.JSON(), nullable=True))

    op.create_table(
        "social_qa",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("keywords", sa.Text(), nullable=True),
        sa.Column("category", sa.String(60), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("hit_count", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_social_qa_enabled", "social_qa", ["enabled"])

    op.create_table(
        "social_ai_logs",
        sa.Column("id", _big(), primary_key=True),
        sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("inbound_message_id", _big(), nullable=True),
        sa.Column("reply_message_id", _big(), nullable=True),
        sa.Column("mode", sa.String(20), nullable=True),
        sa.Column("guest_text", sa.Text(), nullable=True),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("qa_ids", sa.JSON(), nullable=True),
        sa.Column("qa_scores", sa.JSON(), nullable=True),
        sa.Column("used_qa_ids", sa.JSON(), nullable=True),
        sa.Column("workflow_step", sa.String(60), nullable=True),
        sa.Column("failed_attempts", sa.Integer(), nullable=True),
        sa.Column("bypassed", sa.Boolean(), nullable=True),
        sa.Column("violations", sa.JSON(), nullable=True),
        sa.Column("regenerated", sa.Boolean(), nullable=True),
        sa.Column("handoff", sa.Boolean(), nullable=True),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_social_ai_logs_contact_id", "social_ai_logs", ["contact_id"])
    op.create_index("ix_social_ai_logs_created_at", "social_ai_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_social_ai_logs_created_at", table_name="social_ai_logs")
    op.drop_index("ix_social_ai_logs_contact_id", table_name="social_ai_logs")
    op.drop_table("social_ai_logs")
    op.drop_index("ix_social_qa_enabled", table_name="social_qa")
    op.drop_table("social_qa")
    for column in ("workflow_data", "workflow_bypassed", "workflow_completed", "workflow_failed_attempts", "workflow_step"):
        op.drop_column("social_contacts", column)
    op.drop_index("ix_social_messages_sent_by", table_name="social_messages")
    op.drop_column("social_messages", "sent_by")
    with op.batch_alter_table("social_messages") as batch:
        batch.alter_column("sender_user_id", new_column_name="sent_by")
