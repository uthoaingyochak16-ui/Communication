"""Shared stale-while-revalidate cache for heavy aggregates (app/stats_cache.py)."""
import sqlalchemy as sa
from alembic import op

revision = "20260929_0016"
down_revision = "20260929_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "stats_cache" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "stats_cache",
            sa.Column("key", sa.String(200), primary_key=True),
            sa.Column("value", sa.Text(), nullable=False, server_default="null"),
            sa.Column("computed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )


def downgrade() -> None:
    op.drop_table("stats_cache")
