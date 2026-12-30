"""Extra phone numbers / e-mails of a guest (customer_contacts).

Revision ID: 20261104_0044
Revises: 20261103_0043
"""
from alembic import op
import sqlalchemy as sa


revision = "20261104_0044"
down_revision = "20261103_0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "customer_contacts" in inspector.get_table_names():
        return
    op.create_table(
        "customer_contacts",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("value", sa.String(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("kind", "key", name="uq_customer_contact_kind_key"),
    )
    op.create_index("ix_customer_contacts_customer_id", "customer_contacts", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_customer_contacts_customer_id", table_name="customer_contacts")
    op.drop_table("customer_contacts")
