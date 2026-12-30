"""Softphone call history + recordings (call_records)."""
from alembic import op
import sqlalchemy as sa

revision = "20261119_0059"
down_revision = "20261118_0058"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "call_records",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_id", sa.BigInteger(), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("phone", sa.String(), nullable=False, server_default=""),
        sa.Column("provider", sa.String(), nullable=False, server_default=""),
        sa.Column("sip_number", sa.String(), nullable=False, server_default=""),
        sa.Column("direction", sa.String(), nullable=False, server_default="out"),
        sa.Column("status", sa.String(), nullable=False, server_default="calling"),
        sa.Column("end_cause", sa.String(), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("record_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recording_file", sa.String(), nullable=True),
        sa.Column("recording_size", sa.Integer(), nullable=True),
        sa.Column("recording_mime", sa.String(), nullable=True),
    )
    op.create_index("ix_call_records_user_id", "call_records", ["user_id"])
    op.create_index("ix_call_records_customer_id", "call_records", ["customer_id"])
    op.create_index("ix_call_records_started_at", "call_records", ["started_at"])

def downgrade():
    op.drop_table("call_records")
