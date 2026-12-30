"""Persist cumulative API CPU usage by feature.

Revision ID: 20261122_0062
Revises: 20261121_0061
"""
from alembic import op
import sqlalchemy as sa


revision = "20261122_0062"
down_revision = "20261121_0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feature_cpu_usage",
        sa.Column("feature", sa.String(length=40), primary_key=True),
        sa.Column("cpu_seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("request_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("feature_cpu_usage")
