"""Family links between guest profiles (customer_family_links).

Revision ID: 20261107_0047
Revises: 20261106_0046
"""
from alembic import op
import sqlalchemy as sa


revision = "20261107_0047"
down_revision = "20261106_0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "customer_family_links" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "customer_family_links",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("related_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relation", sa.String(), nullable=False, server_default=""),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("customer_id", "related_id", name="uq_customer_family_pair"),
    )
    op.create_index("ix_customer_family_links_customer_id", "customer_family_links", ["customer_id"])
    op.create_index("ix_customer_family_links_related_id", "customer_family_links", ["related_id"])


def downgrade() -> None:
    op.drop_index("ix_customer_family_links_related_id", table_name="customer_family_links")
    op.drop_index("ix_customer_family_links_customer_id", table_name="customer_family_links")
    op.drop_table("customer_family_links")
