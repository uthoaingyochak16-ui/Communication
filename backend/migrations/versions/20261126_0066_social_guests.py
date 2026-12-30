"""Social Inbox: one guest profile across platforms, message attachments / reactions, who made a lead.

Existing conversations get a profile each; conversations with the same mobile number or e-mail share one.

Revision ID: 20261126_0066
Revises: 20261125_0065
"""
import json
from datetime import datetime

from alembic import op
import sqlalchemy as sa


revision = "20261126_0066"
down_revision = "20261125_0065"
branch_labels = None
depends_on = None


def _json(value):
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value) if value else {}
    except (TypeError, ValueError):
        return {}


def upgrade() -> None:
    op.create_table(
        "social_guests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=True),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("email", sa.String(length=200), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("profile", sa.JSON(), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_social_guests_phone", "social_guests", ["phone"])
    op.create_index("ix_social_guests_email", "social_guests", ["email"])
    op.create_index("ix_social_guests_created_at", "social_guests", ["created_at"])
    op.add_column("social_contacts", sa.Column("guest_id", sa.Integer(), sa.ForeignKey("social_guests.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_social_contacts_guest_id", "social_contacts", ["guest_id"])
    op.add_column("social_messages", sa.Column("attachments", sa.JSON(), nullable=True))
    op.add_column("social_messages", sa.Column("reaction", sa.String(length=16), nullable=True))
    op.add_column("social_messages", sa.Column("guest_reaction", sa.String(length=16), nullable=True))
    op.add_column("social_leads", sa.Column("guest_id", sa.Integer(), sa.ForeignKey("social_guests.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_social_leads_guest_id", "social_leads", ["guest_id"])
    op.add_column("social_leads", sa.Column("created_via", sa.String(length=10), nullable=True, server_default="human"))

    # one profile per person for the conversations that already exist
    bind = op.get_bind()
    contacts = bind.execute(sa.text(
        "SELECT id, name, phone, details, profile, created_at FROM social_contacts "
        "WHERE external_id NOT LIKE 'aitest-%' ORDER BY id")).mappings().all()
    guests = sa.table("social_guests", sa.column("id", sa.Integer), sa.column("name"), sa.column("phone"), sa.column("email"),
                      sa.column("details"), sa.column("profile", sa.JSON), sa.column("extra", sa.JSON),
                      sa.column("created_at"), sa.column("updated_at"))
    by_key: dict[str, int] = {}
    for c in contacts:
        profile = _json(c["profile"])
        email = str(profile.get("email") or "").strip().lower()
        keys = [k for k in (f"p:{c['phone']}" if c["phone"] else "", f"e:{email}" if email else "") if k]
        guest_id = next((by_key[k] for k in keys if k in by_key), None)
        if guest_id is None:
            now = c["created_at"] or datetime.now()
            guest_id = bind.execute(guests.insert().values(
                name=c["name"] or "", phone=c["phone"] or "", email=email, details=c["details"] or "",
                profile={k: v for k, v in profile.items() if k not in ("email", "extra")},
                extra=profile.get("extra") or [], created_at=now, updated_at=now,
            ).returning(guests.c.id)).scalar()
        for k in keys:
            by_key.setdefault(k, guest_id)
        bind.execute(sa.text("UPDATE social_contacts SET guest_id = :g WHERE id = :c"), {"g": guest_id, "c": c["id"]})
    bind.execute(sa.text(
        "UPDATE social_leads SET guest_id = (SELECT guest_id FROM social_contacts WHERE social_contacts.id = social_leads.contact_id)"))


def downgrade() -> None:
    op.drop_column("social_leads", "created_via")
    op.drop_index("ix_social_leads_guest_id", "social_leads")
    op.drop_column("social_leads", "guest_id")
    op.drop_column("social_messages", "guest_reaction")
    op.drop_column("social_messages", "reaction")
    op.drop_column("social_messages", "attachments")
    op.drop_index("ix_social_contacts_guest_id", "social_contacts")
    op.drop_column("social_contacts", "guest_id")
    op.drop_table("social_guests")
