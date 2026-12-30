"""Custom user profile fields, chat attachments, group chat and broadcast messages.

Idempotent: on a brand-new database revision 0001/0002 do not yet create these,
so this migration both adds the new columns to existing tables and creates the
new tables (checkfirst=True keeps it safe to re-run).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.orm import Session

from app import models

revision = "20260922_0005"
down_revision = "20260921_0004"
branch_labels = None
depends_on = None

_USER_COLUMNS = (("extra_data", sa.JSON(), "{}"),)

_CHAT_MESSAGE_COLUMNS = (
    ("kind", sa.String(), "text"),
    ("attachment_url", sa.String(), None),
    ("attachment_name", sa.String(), None),
    ("attachment_size", sa.Integer(), None),
    ("attachment_mime", sa.String(), None),
)

_NEW_TABLES = [
    models.UserField.__table__,
    models.GroupMessage.__table__,
    models.GroupMessageRead.__table__,
    models.BroadcastMessage.__table__,
    models.BroadcastMessageRead.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    existing_user_cols = {c["name"] for c in inspector.get_columns("users")}
    for name, type_, default in _USER_COLUMNS:
        if name not in existing_user_cols:
            op.add_column("users", sa.Column(name, type_, nullable=True, server_default=default))

    existing_chat_cols = {c["name"] for c in inspector.get_columns("chat_messages")}
    for name, type_, default in _CHAT_MESSAGE_COLUMNS:
        if name not in existing_chat_cols:
            op.add_column("chat_messages", sa.Column(name, type_, nullable=True, server_default=default))

    models.Base.metadata.create_all(bind=bind, tables=_NEW_TABLES, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    models.Base.metadata.drop_all(bind=bind, tables=list(reversed(_NEW_TABLES)), checkfirst=True)
    with op.batch_alter_table("chat_messages") as batch:
        existing = {c["name"] for c in sa.inspect(bind).get_columns("chat_messages")}
        for name, _t, _d in _CHAT_MESSAGE_COLUMNS:
            if name in existing:
                batch.drop_column(name)
    with op.batch_alter_table("users") as batch:
        existing = {c["name"] for c in sa.inspect(bind).get_columns("users")}
        for name, _t, _d in _USER_COLUMNS:
            if name in existing:
                batch.drop_column(name)
