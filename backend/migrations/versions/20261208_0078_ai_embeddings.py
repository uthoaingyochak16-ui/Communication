"""Semantic search for the inbox AI: one meaning-vector per knowledge entry / sheet row.

ADDITIVE ONLY — one new table; nothing existing changes.

Revision ID: 20261208_0078
Revises: 20261207_0077
"""
from alembic import op
import sqlalchemy as sa


revision = "20261208_0078"
down_revision = "20261207_0077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "ai_embeddings" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "ai_embeddings",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("ref_id", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("dim", sa.Integer(), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("kind", "ref_id", "model", name="uq_ai_embeddings_ref_model"),
    )
    op.create_index("ix_ai_embeddings_model", "ai_embeddings", ["model"])


def downgrade() -> None:
    op.drop_table("ai_embeddings")
