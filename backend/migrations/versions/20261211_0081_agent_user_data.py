"""AI agent: the user data it writes (requests / complaints / feedback / donation inquiries, chat registrations),
the confirm-before-save step, a write audit log, and "internal" knowledge the agent must never reveal.

ADDITIVE ONLY — three new tables and new nullable / defaulted columns. No existing row is changed or deleted.
(On PostgreSQL 11+ adding a column with a constant default does not rewrite the table.)

  new tables
    guest_requests       appointment | service | complaint | donation_inquiry | feedback | callback, one ticket each
    ai_pending_actions   a write the agent proposed and the guest still has to confirm ("হ্যাঁ") — idempotent
    ai_write_audit       every write attempt by the agent: ok | duplicate | rejected | denied, with before / after

  new columns
    registrations        status, cancelled_at, cancel_reason, source, social_contact_id, guest_id, idempotency_key
    social_qa            visibility (public | internal)
    knowledge_sheets     visibility (public | internal)
    knowledge_variables  visibility (public | internal)

Revision ID: 20261211_0081
Revises: 20261210_0080
"""
from alembic import op
import sqlalchemy as sa


revision = "20261211_0081"
down_revision = "20261210_0080"
branch_labels = None
depends_on = None

BigID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())

    # ── user data the agent writes ────────────────────────────────────────
    if "guest_requests" not in tables:
        op.create_table(
            "guest_requests",
            sa.Column("id", BigID, primary_key=True),
            sa.Column("ref_no", sa.String(length=24), nullable=False, unique=True),  # e.g. CMP-2611-000123
            sa.Column("kind", sa.String(length=20), nullable=False),  # appointment|service|complaint|donation_inquiry|feedback|callback
            sa.Column("guest_id", sa.Integer(), sa.ForeignKey("social_guests.id", ondelete="SET NULL"), nullable=True),
            sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="SET NULL"), nullable=True),
            sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
            sa.Column("branch", sa.String(length=80), nullable=True),
            sa.Column("category", sa.String(length=40), nullable=True),  # complaint: fee|staff|schedule|service|website|other
            sa.Column("priority", sa.String(length=10), nullable=False, server_default="normal"),  # low|normal|high|urgent
            sa.Column("status", sa.String(length=12), nullable=False, server_default="open"),  # open|in_progress|resolved|cancelled
            sa.Column("subject", sa.String(length=200), nullable=False, server_default=""),
            sa.Column("details", sa.Text(), nullable=False, server_default=""),
            # kind-specific fields: preferred_date / preferred_time (appointment), amount_bdt + purpose (donation
            # inquiry — never card / bank / mobile-wallet numbers), rating 1-5 (feedback)
            sa.Column("data", sa.JSON(), nullable=True),
            sa.Column("name", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("phone", sa.String(length=30), nullable=False, server_default=""),
            sa.Column("handed_over", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("assigned_to", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_via", sa.String(length=10), nullable=False, server_default="ai"),  # ai|staff|form
            sa.Column("idempotency_key", sa.String(length=80), nullable=True, unique=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
        )
        for col in ("guest_id", "contact_id", "kind", "status", "phone", "created_at"):
            op.create_index(f"ix_guest_requests_{col}", "guest_requests", [col])

    if "ai_pending_actions" not in tables:
        op.create_table(
            "ai_pending_actions",
            sa.Column("id", BigID, primary_key=True),
            sa.Column("contact_id", sa.Integer(), sa.ForeignKey("social_contacts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tool", sa.String(length=40), nullable=False),  # register|cancel_registration|update_profile|create_request|...
            sa.Column("payload", sa.JSON(), nullable=True),  # validated + normalized fields, shown to the guest to confirm
            sa.Column("idempotency_key", sa.String(length=80), nullable=False, unique=True),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="awaiting"),  # awaiting|done|cancelled|expired|failed
            sa.Column("result_ref", sa.String(length=60), nullable=True),  # e.g. registration reg_id / request ref_no
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("decided_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_ai_pending_actions_contact_status", "ai_pending_actions", ["contact_id", "status"])

    if "ai_write_audit" not in tables:
        op.create_table(
            "ai_write_audit",
            sa.Column("id", BigID, primary_key=True),
            sa.Column("contact_id", sa.Integer(), nullable=True),  # kept even if the conversation is deleted
            sa.Column("guest_id", sa.Integer(), nullable=True),
            sa.Column("tool", sa.String(length=40), nullable=False),
            sa.Column("target_table", sa.String(length=40), nullable=False),
            sa.Column("target_id", sa.String(length=40), nullable=True),
            sa.Column("action", sa.String(length=12), nullable=False),  # create|update|cancel|propose|confirm|read
            sa.Column("outcome", sa.String(length=12), nullable=False),  # ok|duplicate|rejected|denied|needs_input
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("before", sa.JSON(), nullable=True),
            sa.Column("after", sa.JSON(), nullable=True),  # phone numbers stored masked (01XXXXXX123)
            sa.Column("idempotency_key", sa.String(length=80), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_ai_write_audit_contact", "ai_write_audit", ["contact_id", "created_at"])
        op.create_index("ix_ai_write_audit_target", "ai_write_audit", ["target_table", "target_id"])

    # ── registrations made in chat ───────────────────────────────────────
    have = _columns("registrations")
    with op.batch_alter_table("registrations") as b:
        if "status" not in have:
            b.add_column(sa.Column("status", sa.String(length=12), nullable=False, server_default="active"))  # active|cancelled
        if "cancelled_at" not in have:
            b.add_column(sa.Column("cancelled_at", sa.DateTime(), nullable=True))
        if "cancel_reason" not in have:
            b.add_column(sa.Column("cancel_reason", sa.String(length=300), nullable=True))
        if "source" not in have:
            b.add_column(sa.Column("source", sa.String(length=20), nullable=False, server_default="form"))  # form|import|ai_chat|staff
        if "social_contact_id" not in have:
            b.add_column(sa.Column("social_contact_id", sa.Integer(), nullable=True))
        if "guest_id" not in have:
            b.add_column(sa.Column("guest_id", sa.Integer(), nullable=True))
        if "idempotency_key" not in have:
            b.add_column(sa.Column("idempotency_key", sa.String(length=80), nullable=True))
    have_ix = _indexes("registrations")
    if "ix_registrations_guest_id" not in have_ix:
        op.create_index("ix_registrations_guest_id", "registrations", ["guest_id"])
    if "ix_registrations_social_contact_id" not in have_ix:
        op.create_index("ix_registrations_social_contact_id", "registrations", ["social_contact_id"])
    if "uq_registrations_idempotency_key" not in have_ix:
        op.create_index("uq_registrations_idempotency_key", "registrations", ["idempotency_key"], unique=True)

    # ── knowledge the agent must never tell a guest ──────────────────────
    for table in ("social_qa", "knowledge_sheets", "knowledge_variables"):
        if "visibility" not in _columns(table):
            with op.batch_alter_table(table) as b:
                b.add_column(sa.Column("visibility", sa.String(length=10), nullable=False, server_default="public"))


def downgrade() -> None:
    # idempotent: a database created from the models (db_migrate on an empty DB) may name or lack these objects
    for table in ("knowledge_variables", "knowledge_sheets", "social_qa"):
        if "visibility" in _columns(table):
            with op.batch_alter_table(table) as b:
                b.drop_column("visibility")
    have_ix = _indexes("registrations")
    for name in ("uq_registrations_idempotency_key", "ix_registrations_social_contact_id", "ix_registrations_guest_id"):
        if name in have_ix:
            op.drop_index(name, table_name="registrations")
    have = _columns("registrations")
    drop = [c for c in ("idempotency_key", "guest_id", "social_contact_id", "source", "cancel_reason", "cancelled_at", "status") if c in have]
    if drop:
        with op.batch_alter_table("registrations") as b:
            for col in drop:
                b.drop_column(col)
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in ("ai_write_audit", "ai_pending_actions", "guest_requests"):
        if table in tables:
            op.drop_table(table)
