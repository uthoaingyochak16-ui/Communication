"""দৈনিক পরিবর্তন: change journal, daily summary, archive and software versions (app/activity_journal.py).

ADDITIVE ONLY — four new tables: activity_events, activity_events_archive, daily_digests, app_releases.
No existing table, column or row is changed. Idempotent: each table / index is created only when it is not there
yet. Downgrade drops only these tables.

Revision ID: 20261222_0091
Revises: 20261221_0090
"""
from alembic import op
import sqlalchemy as sa


revision = "20261222_0091"
down_revision = "20261221_0090"
branch_labels = None
depends_on = None

EVENT_TABLES = ("activity_events", "activity_events_archive")


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes(table)}


def _event_table(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("day", sa.String(length=10), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("action", sa.String(length=10), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("label", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("fields", sa.JSON(), nullable=True),
        sa.Column("group_id", sa.String(length=64), nullable=True),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column("actor_name", sa.String(length=120), nullable=False, server_default=""),
    )


def upgrade() -> None:
    tables = _tables()
    for name in EVENT_TABLES:
        if name not in tables:
            _event_table(name)
        have = _indexes(name)
        for col in ("day", "group_id", "actor_id"):
            ix = f"ix_{name}_{col}"
            if ix not in have:
                op.create_index(ix, name, [col])
    if "daily_digests" not in tables:
        op.create_table(
            "daily_digests",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("day", sa.String(length=10), nullable=False),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("events", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("built_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("day", name="uq_daily_digests_day"),
        )
    if "app_releases" not in tables:
        op.create_table(
            "app_releases",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("fingerprint", sa.String(length=40), nullable=False),
            sa.Column("migration", sa.String(length=60), nullable=False, server_default=""),
            sa.Column("files", sa.JSON(), nullable=True),
            sa.Column("changed", sa.JSON(), nullable=True),
            sa.Column("at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("fingerprint", name="uq_app_releases_fingerprint"),
        )
        op.create_index("ix_app_releases_at", "app_releases", ["at"])


def downgrade() -> None:
    tables = _tables()
    if "app_releases" in tables:
        op.drop_index("ix_app_releases_at", table_name="app_releases")
        op.drop_table("app_releases")
    if "daily_digests" in tables:
        op.drop_table("daily_digests")
    for name in EVENT_TABLES:
        if name in tables:
            for col in ("day", "group_id", "actor_id"):
                ix = f"ix_{name}_{col}"
                if ix in _indexes(name):
                    op.drop_index(ix, table_name=name)
            op.drop_table(name)
