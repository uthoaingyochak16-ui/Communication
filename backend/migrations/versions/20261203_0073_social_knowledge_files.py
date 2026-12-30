"""Files in the Social AI knowledge base (their text, readable by staff) and the link from a Q&A entry to its file.

Additive only: a new table and one nullable column; nothing existing is changed or removed.

Revision ID: 20261203_0073
Revises: 20261202_0072
"""
from alembic import op
import sqlalchemy as sa


revision = "20261203_0073"
down_revision = "20261202_0072"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "social_knowledge_files" not in _tables():
        op.create_table(
            "social_knowledge_files",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("filename", sa.String(255), nullable=False),
            sa.Column("title", sa.String(200), nullable=False, server_default=""),
            sa.Column("category", sa.String(60), server_default=""),
            sa.Column("content_type", sa.String(120), server_default=""),
            sa.Column("size_bytes", sa.Integer(), server_default="0"),
            sa.Column("kind", sa.String(12), server_default="document"),
            sa.Column("text", sa.Text(), nullable=False, server_default=""),
            sa.Column("entry_count", sa.Integer(), server_default="0"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("note", sa.Text(), server_default=""),
            sa.Column("created_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
    if "file_id" not in _columns("social_qa"):
        with op.batch_alter_table("social_qa") as batch:
            batch.add_column(sa.Column("file_id", sa.Integer(), nullable=True))
            batch.create_foreign_key("fk_social_qa_file_id", "social_knowledge_files", ["file_id"], ["id"], ondelete="CASCADE")
            batch.create_index("ix_social_qa_file_id", ["file_id"])


def downgrade() -> None:
    if "file_id" in _columns("social_qa"):
        indexes = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("social_qa")}
        with op.batch_alter_table("social_qa") as batch:
            if "ix_social_qa_file_id" in indexes:
                batch.drop_index("ix_social_qa_file_id")
            batch.drop_column("file_id")  # its foreign key goes with it
    if "social_knowledge_files" in _tables():
        op.drop_table("social_knowledge_files")
