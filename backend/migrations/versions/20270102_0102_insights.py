"""বিশ্লেষণ: program feedback links (NPS) and saved views / overview cards.

Additive and idempotent: two new tables, nothing existing is changed.

Revision ID: 20270102_0102
Revises: 20270101_0101
"""
from alembic import op
import sqlalchemy as sa


revision = "20270102_0102"
down_revision = "20270101_0101"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    tables = _tables()
    id_type = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    if "program_feedback" not in tables:
        op.create_table(
            "program_feedback",
            sa.Column("id", id_type, primary_key=True, autoincrement=True),
            sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("registration_id", id_type, sa.ForeignKey("registrations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("customer_id", sa.String(), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
            sa.Column("token", sa.String(length=40), nullable=False),
            sa.Column("score", sa.Integer(), nullable=True),
            sa.Column("comment", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("submitted_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("token", name="uq_program_feedback_token"),
        )
    if "insight_views" not in tables:
        op.create_table(
            "insight_views",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=80), nullable=False, server_default=""),
            sa.Column("config", sa.JSON(), nullable=False),
            sa.Column("is_dashboard", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
    wanted = {
        "program_feedback": {"ix_program_feedback_project_id": ["project_id"],
                             "ix_program_feedback_registration_id": ["registration_id"]},
        "insight_views": {"ix_insight_views_user_id": ["user_id"]},
    }
    for table, items in wanted.items():
        have = _indexes(table)
        for name, cols in items.items():
            if name not in have:
                op.create_index(name, table, cols)


def downgrade() -> None:
    tables = _tables()
    for table in ("insight_views", "program_feedback"):
        if table in tables:
            for name in _indexes(table):
                if name.startswith("ix_"):
                    op.drop_index(name, table_name=table)
            op.drop_table(table)
