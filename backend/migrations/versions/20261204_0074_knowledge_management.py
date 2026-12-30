"""AI knowledge management: data class, life cycle, validity, review, soft delete and index status on the Q&A
entries; volatile variables; one audit + version table; import previews; saved views; sources on the AI log.

ADDITIVE ONLY — new columns (all nullable or with a server default) and new tables. No existing row is changed
or removed: every existing Q&A becomes data_class=static, status=active, version=1, index_status=indexed.

Revision ID: 20261204_0074
Revises: 20261203_0073
"""
from alembic import op
import sqlalchemy as sa


revision = "20261204_0074"
down_revision = "20261203_0073"
branch_labels = None
depends_on = None

BIG = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

QA_COLUMNS = (
    ("data_class", lambda: sa.Column("data_class", sa.String(10), nullable=False, server_default="static")),
    ("status", lambda: sa.Column("status", sa.String(12), nullable=False, server_default="active")),
    ("version", lambda: sa.Column("version", sa.Integer(), nullable=False, server_default="1")),
    ("valid_from", lambda: sa.Column("valid_from", sa.DateTime(), nullable=True)),
    ("valid_to", lambda: sa.Column("valid_to", sa.DateTime(), nullable=True)),
    ("review_due", lambda: sa.Column("review_due", sa.Date(), nullable=True)),
    ("reviewed_at", lambda: sa.Column("reviewed_at", sa.DateTime(), nullable=True)),
    ("owner_id", lambda: sa.Column("owner_id", sa.String(), nullable=True)),
    ("tags", lambda: sa.Column("tags", sa.JSON(), nullable=True)),
    ("pending_change", lambda: sa.Column("pending_change", sa.JSON(), nullable=True)),
    ("deleted_at", lambda: sa.Column("deleted_at", sa.DateTime(), nullable=True)),
    ("updated_by", lambda: sa.Column("updated_by", sa.String(), nullable=True)),
    ("index_status", lambda: sa.Column("index_status", sa.String(10), nullable=False, server_default="indexed")),
    ("index_error", lambda: sa.Column("index_error", sa.Text(), nullable=True)),
)


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    have = _columns("social_qa")
    for name, column in QA_COLUMNS:
        if name not in have:
            op.add_column("social_qa", column())
    if "ix_social_qa_status" not in _indexes("social_qa"):
        op.create_index("ix_social_qa_status", "social_qa", ["status"])
    if "ix_social_qa_deleted_at" not in _indexes("social_qa"):
        op.create_index("ix_social_qa_deleted_at", "social_qa", ["deleted_at"])
    if "deleted_at" not in _columns("social_knowledge_files"):
        op.add_column("social_knowledge_files", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    if "sources" not in _columns("social_ai_logs"):
        op.add_column("social_ai_logs", sa.Column("sources", sa.JSON(), nullable=True))

    tables = _tables()
    if "knowledge_variables" not in tables:
        op.create_table(
            "knowledge_variables",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("key", sa.String(60), nullable=False, unique=True),
            sa.Column("label", sa.String(160), nullable=False, server_default=""),
            sa.Column("value", sa.Text(), nullable=False, server_default=""),
            sa.Column("value_type", sa.String(10), nullable=False, server_default="text"),
            sa.Column("unit", sa.String(30), server_default=""),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("fresh_hours", sa.Integer(), nullable=False, server_default="24"),
            sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
            sa.Column("source_ref", sa.String(120), server_default=""),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("value_updated_at", sa.DateTime(), nullable=True),
            sa.Column("updated_by", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_knowledge_variables_deleted_at", "knowledge_variables", ["deleted_at"])
    if "knowledge_changes" not in tables:
        op.create_table(
            "knowledge_changes",
            sa.Column("id", BIG, primary_key=True, autoincrement=True),
            sa.Column("entity", sa.String(12), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("action", sa.String(12), nullable=False),
            sa.Column("before", sa.JSON(), nullable=True),
            sa.Column("after", sa.JSON(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=True),
            sa.Column("source", sa.String(20), server_default="ui"),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_knowledge_changes_entity", "knowledge_changes", ["entity", "entity_id"])
        op.create_index("ix_knowledge_changes_created_at", "knowledge_changes", ["created_at"])
    if "knowledge_imports" not in tables:
        op.create_table(
            "knowledge_imports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("filename", sa.String(255), server_default=""),
            sa.Column("target", sa.String(12), nullable=False, server_default="qa"),
            sa.Column("rows", sa.JSON(), nullable=False),
            sa.Column("report", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(12), nullable=False, server_default="preview"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    if "knowledge_saved_views" not in tables:
        op.create_table(
            "knowledge_saved_views",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("page", sa.String(20), nullable=False, server_default="items"),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("filters", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_knowledge_saved_views_user_id", "knowledge_saved_views", ["user_id"])


def downgrade() -> None:
    tables = _tables()
    for table in ("knowledge_saved_views", "knowledge_imports", "knowledge_changes", "knowledge_variables"):
        if table in tables:
            op.drop_table(table)
    if "sources" in _columns("social_ai_logs"):
        with op.batch_alter_table("social_ai_logs") as batch:
            batch.drop_column("sources")
    if "deleted_at" in _columns("social_knowledge_files"):
        with op.batch_alter_table("social_knowledge_files") as batch:
            batch.drop_column("deleted_at")
    indexes = _indexes("social_qa")
    have = _columns("social_qa")
    with op.batch_alter_table("social_qa") as batch:
        for name in ("ix_social_qa_status", "ix_social_qa_deleted_at"):
            if name in indexes:
                batch.drop_index(name)
        for name, _ in QA_COLUMNS:
            if name in have:
                batch.drop_column(name)
