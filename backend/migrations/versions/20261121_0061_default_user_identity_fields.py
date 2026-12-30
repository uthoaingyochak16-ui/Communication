"""Add default identity fields to every user profile schema.

Revision ID: 20261121_0061
Revises: 20261120_0060
"""
from alembic import op
import sqlalchemy as sa


revision = "20261121_0061"
down_revision = "20261120_0060"
branch_labels = None
depends_on = None


_FIELDS = (
    ("nid_number", "জাতীয় পরিচয়পত্র (NID) নম্বর"),
    ("birth_certificate_number", "জন্মনিবন্ধন নম্বর"),
    ("passport_number", "পাসপোর্ট নম্বর"),
)


def upgrade() -> None:
    bind = op.get_bind()
    fields = sa.table(
        "user_fields",
        sa.column("key", sa.String()),
        sa.column("label", sa.String()),
        sa.column("type", sa.String()),
        sa.column("options", sa.JSON()),
        sa.column("required", sa.Boolean()),
        sa.column("position", sa.Integer()),
    )
    existing = set(bind.execute(sa.select(fields.c.key)).scalars())
    position = bind.execute(sa.select(sa.func.coalesce(sa.func.max(fields.c.position), -1))).scalar_one()
    for key, label in _FIELDS:
        if key not in existing:
            position += 1
            bind.execute(fields.insert().values(
                key=key, label=label, type="text", options=[], required=False, position=position,
            ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM user_fields WHERE key IN ('nid_number', 'birth_certificate_number', 'passport_number')"))
