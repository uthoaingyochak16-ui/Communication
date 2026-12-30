"""Group isolation of guests and project-less tasks, and logout revocation.

* customer_groups (customer_id, group_id): which groups may see a guest
* tasks.group_id: owner group of manual / social leads (no event)
* revoked_tokens: login tokens ended by Logout
* rate_limit_hits: login / registration limits shared by every worker
* email_outbox: durable queue for registration / payment emails
Backfill: see app/scope_backfill.py (existing guests keep today's visibility
unless they belong only to group events).
"""
import sqlalchemy as sa
from alembic import op

revision = "20261010_0020"
down_revision = "20261005_0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "customer_groups" not in tables:
        op.create_table(
            "customer_groups",
            sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("group_id", sa.String(), primary_key=True, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_customer_groups_group_customer", "customer_groups", ["group_id", "customer_id"])
    if "revoked_tokens" not in tables:
        op.create_table(
            "revoked_tokens",
            sa.Column("jti", sa.String(), primary_key=True),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"])
    if "rate_limit_hits" not in tables:
        op.create_table(
            "rate_limit_hits",
            sa.Column("key", sa.String(), primary_key=True),
            sa.Column("window_start", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        )
    if "email_outbox" not in tables:
        op.create_table(
            "email_outbox",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("registration_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
                      sa.ForeignKey("registrations.id", ondelete="CASCADE"), nullable=True),
            sa.Column("to", sa.String(), nullable=False),
            sa.Column("subject", sa.String(), nullable=False, server_default=""),
            sa.Column("html", sa.Text(), nullable=False, server_default=""),
            sa.Column("cc", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_attempt_at", sa.DateTime(), nullable=True),
            sa.Column("locked_at", sa.DateTime(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("sent_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_email_outbox_due", "email_outbox", ["status", "next_attempt_at"])
        op.create_index("ix_email_outbox_registration_id", "email_outbox", ["registration_id"])
    columns = {c["name"] for c in sa.inspect(bind).get_columns("tasks")}
    if "group_id" not in columns:
        op.add_column("tasks", sa.Column("group_id", sa.String(), nullable=True))
        if bind.dialect.name == "postgresql":
            op.create_foreign_key("fk_tasks_group_id", "tasks", "groups", ["group_id"], ["id"], ondelete="SET NULL")
            op.execute("CREATE INDEX IF NOT EXISTS ix_tasks_group_id ON tasks (group_id) WHERE group_id IS NOT NULL")
        else:
            op.create_index("ix_tasks_group_id", "tasks", ["group_id"])

    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from app import scope_backfill
    scope_backfill.run(bind)


def downgrade() -> None:
    op.drop_index("ix_tasks_group_id", table_name="tasks")
    op.drop_column("tasks", "group_id")
    op.drop_table("email_outbox")
    op.drop_table("rate_limit_hits")
    op.drop_table("revoked_tokens")
    op.drop_table("customer_groups")
