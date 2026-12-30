"""Front-page banners (Settings → ব্যানার).

Revision ID: 20261026_0035
Revises: 20261025_0034
"""
from alembic import op
import sqlalchemy as sa

revision = "20261026_0035"
down_revision = "20261025_0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "banners",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False, server_default="custom"),
        sa.Column("title", sa.String(), nullable=False, server_default=""),
        sa.Column("subtitle", sa.String(), nullable=False, server_default=""),
        sa.Column("cta_label", sa.String(), nullable=False, server_default=""),
        sa.Column("cta_link", sa.String(), nullable=False, server_default=""),
        sa.Column("project_id", sa.String(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("background", sa.String(), nullable=False, server_default="ocean"),
        sa.Column("image_url", sa.String(), nullable=False, server_default=""),
        sa.Column("overlay", sa.Integer(), nullable=False, server_default="45"),
        sa.Column("text_theme", sa.String(), nullable=False, server_default="light"),
        sa.Column("align", sa.String(), nullable=False, server_default="left"),
        sa.Column("icon", sa.String(), nullable=False, server_default="ti-speakerphone"),
        sa.Column("audience", sa.String(), nullable=False, server_default="all"),
        sa.Column("starts_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("banners")
