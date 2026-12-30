"""SSLCommerz payments table for paid event registrations."""
import sqlalchemy as sa
from alembic import op

from app import models

revision = "20260922_0006"
down_revision = "20260922_0005"
branch_labels = None
depends_on = None

_NEW_TABLES = [models.Payment.__table__]


def upgrade() -> None:
    bind = op.get_bind()
    models.Base.metadata.create_all(bind=bind, tables=_NEW_TABLES, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    models.Base.metadata.drop_all(bind=bind, tables=_NEW_TABLES, checkfirst=True)
