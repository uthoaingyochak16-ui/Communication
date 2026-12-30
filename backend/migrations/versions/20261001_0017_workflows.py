"""Agentic workflows: templates, runs, recipient snapshots, approval queue;
guest email opt-out; agent audit log run link."""
import sqlalchemy as sa
from alembic import op

revision = "20261001_0017"
down_revision = "20260929_0016"
branch_labels = None
depends_on = None

BIG = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _has_col(table, col):
    return col in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if not _has_col("customers", "email_opt_out"):
        op.add_column("customers", sa.Column("email_opt_out", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "agent_audit_log" in tables and not _has_col("agent_audit_log", "run_id"):
        op.add_column("agent_audit_log", sa.Column("run_id", BIG, nullable=True))
        op.create_index("ix_agent_audit_log_run_id", "agent_audit_log", ["run_id"])
    if "workflow_templates" not in tables:
        op.create_table(
            "workflow_templates",
            sa.Column("id", BIG, primary_key=True, autoincrement=True),
            sa.Column("key", sa.String(120), nullable=False, unique=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("description", sa.String(), server_default=""),
            sa.Column("trigger_keywords", sa.JSON()),
            sa.Column("params_schema", sa.JSON()),
            sa.Column("steps", sa.JSON(), nullable=False),
            sa.Column("tier", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("source", sa.String(), nullable=False, server_default="prebuilt"),
            sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime()),
        )
    if "workflow_runs" not in tables:
        op.create_table(
            "workflow_runs",
            sa.Column("id", BIG, primary_key=True, autoincrement=True),
            sa.Column("template_id", BIG, sa.ForeignKey("workflow_templates.id", ondelete="CASCADE"), nullable=False),
            sa.Column("template_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("requested_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="planning"),
            sa.Column("params", sa.JSON()),
            sa.Column("context", sa.JSON()),
            sa.Column("step_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("claimed_by", sa.String(), server_default=""),
            sa.Column("heartbeat_at", sa.DateTime()),
            sa.Column("error", sa.String(), server_default=""),
            sa.Column("created_at", sa.DateTime()),
            sa.Column("finished_at", sa.DateTime()),
        )
        op.create_index("ix_workflow_runs_template_id", "workflow_runs", ["template_id"])
        op.create_index("ix_workflow_runs_requested_by", "workflow_runs", ["requested_by"])
        op.create_index("ix_workflow_runs_status", "workflow_runs", ["status"])
    if "workflow_run_recipients" not in tables:
        op.create_table(
            "workflow_run_recipients",
            sa.Column("id", BIG, primary_key=True, autoincrement=True),
            sa.Column("run_id", BIG, sa.ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("customer_id", sa.String()),
            sa.Column("address", sa.String(), nullable=False),
            sa.Column("name", sa.String(), server_default=""),
            sa.Column("merge", sa.JSON()),
            sa.Column("status", sa.String(), nullable=False, server_default="queued"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("detail", sa.String(), server_default=""),
            sa.Column("sent_at", sa.DateTime()),
            sa.UniqueConstraint("run_id", "address", name="uq_run_recipient"),
        )
        op.create_index("ix_workflow_run_recipients_run_id", "workflow_run_recipients", ["run_id"])
    if "agent_actions" not in tables:
        op.create_table(
            "agent_actions",
            sa.Column("id", BIG, primary_key=True, autoincrement=True),
            sa.Column("run_id", BIG, sa.ForeignKey("workflow_runs.id", ondelete="CASCADE")),
            sa.Column("action_type", sa.String(), nullable=False),
            sa.Column("tier", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("summary", sa.String(), nullable=False, server_default=""),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("recipient_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("payload_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("status", sa.String(), nullable=False, server_default="pending"),
            sa.Column("requested_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("reviewed_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("review_note", sa.String(), server_default=""),
            sa.Column("auto_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime()),
            sa.Column("reviewed_at", sa.DateTime()),
            sa.Column("expires_at", sa.DateTime()),
        )
        op.create_index("ix_agent_actions_run_id", "agent_actions", ["run_id"])
        op.create_index("ix_agent_actions_status", "agent_actions", ["status"])


def downgrade() -> None:
    for t in ("agent_actions", "workflow_run_recipients", "workflow_runs", "workflow_templates"):
        op.drop_table(t)
    op.drop_column("customers", "email_opt_out")
