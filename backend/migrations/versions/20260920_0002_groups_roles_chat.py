"""Groups, dynamic roles/permissions, access grants and 1-to-1 chat.

Revision 0001 creates the schema with Base.metadata.create_all(), so on a brand
new database these tables already exist when this revision runs; on a database
that was stamped at 0001 they do not. create_all(..., tables=[...],
checkfirst=True) handles both. Existing accounts are then placed in a default
group so nobody loses access.
"""
from alembic import op
from sqlalchemy.orm import Session

from app import models
from app.permissions import backfill_legacy_users, seed_roles

revision = "20260920_0002"
down_revision = "20260810_0001"
branch_labels = None
depends_on = None

_TABLES = [
    models.Role.__table__,
    models.RolePermission.__table__,
    models.Group.__table__,
    models.GroupMember.__table__,
    models.JoinRequest.__table__,
    models.DataAccessGrant.__table__,
    models.ChatConversation.__table__,
    models.ChatMessage.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    models.Base.metadata.create_all(bind=bind, tables=_TABLES, checkfirst=True)
    session = Session(bind=bind)
    try:
        seed_roles(session)
        backfill_legacy_users(session)
    finally:
        session.close()


def downgrade() -> None:
    bind = op.get_bind()
    models.Base.metadata.drop_all(bind=bind, tables=list(reversed(_TABLES)), checkfirst=True)
