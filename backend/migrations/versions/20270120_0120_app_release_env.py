"""app_releases.environment: which environment recorded a software version (user 23 Dec 2026).

Test / dev runs are tagged "development"; the change-history report (দৈনিক পরিবর্তন → সফটওয়্যার আপডেট)
shows only "production" (host) versions, so test changes never appear there.

Additive and idempotent (added only when missing; existing rows default to "production" — they were
recorded on the host); working downgrade (drops only this column).

Revision ID: 20270120_0120
Revises: 20270119_0119
"""
from alembic import op
import sqlalchemy as sa


revision = "20270120_0120"
down_revision = "20270119_0119"
branch_labels = None
depends_on = None


def _has() -> bool:
    return "environment" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("app_releases")}


def upgrade() -> None:
    if not _has():
        op.add_column("app_releases", sa.Column("environment", sa.String(length=20), nullable=False,
                                                 server_default="production"))
        op.create_index("ix_app_releases_environment", "app_releases", ["environment"])


def downgrade() -> None:
    if _has():
        op.drop_index("ix_app_releases_environment", table_name="app_releases")
        with op.batch_alter_table("app_releases") as batch:
            batch.drop_column("environment")
