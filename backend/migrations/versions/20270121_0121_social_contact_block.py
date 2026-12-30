"""social_contacts: blocked_at / blocked_by / block_reason (Social Inbox block list, user 30 Dec 2026).

Additive and idempotent (nullable columns, added only when missing); working downgrade.

Revision ID: 20270121_0121
Revises: 20270120_0120
"""
from alembic import op
import sqlalchemy as sa


revision = "20270121_0121"
down_revision = "20270120_0120"
branch_labels = None
depends_on = None

COLUMNS = {"blocked_at": sa.DateTime(), "blocked_by": sa.String(), "block_reason": sa.Text()}


def _have() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("social_contacts")}


def upgrade() -> None:
    have = _have()
    for name, kind in COLUMNS.items():
        if name not in have:
            op.add_column("social_contacts", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    have = _have()
    with op.batch_alter_table("social_contacts") as batch:
        for name in COLUMNS:
            if name in have:
                batch.drop_column(name)
