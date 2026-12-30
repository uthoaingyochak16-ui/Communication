"""Lossless compression for stored chat history.

Revision ID: 20270101_0101
Revises: 20261231_0100
"""
from alembic import op
import sqlalchemy as sa

from app.chat_compression import compress_text, decompress_text


revision = "20270101_0101"
down_revision = "20261231_0100"
branch_labels = None
depends_on = None

_CHAT_TEXT_COLUMNS = (
    ("agent_conversations", "content"),
    ("chat_messages", "body"),
    ("group_messages", "body"),
    ("broadcast_messages", "body"),
    ("social_messages", "body"),
)


def _chat_setting_rows(bind):
    return bind.execute(
        sa.text(
            "SELECT id, value FROM app_settings "
            "WHERE substr(key, 1, 13) = 'ai_chat_conv_' "
            "OR substr(key, 1, 14) = 'ai_chat_index_'"
        )
    ).fetchall()


def _migrate_ai_chat_settings(bind, encode: bool) -> None:
    if "app_settings" not in set(sa.inspect(bind).get_table_names()):
        return
    for row_id, value in _chat_setting_rows(bind):
        if not isinstance(value, str) or not value:
            continue
        converted = compress_text(value) if encode else decompress_text(value)
        if converted != value:
            bind.execute(
                sa.text("UPDATE app_settings SET value = :value WHERE id = :id"),
                {"value": converted, "id": row_id},
            )


def _rewrite_chat_text(bind, encode: bool) -> None:
    tables = set(sa.inspect(bind).get_table_names())
    for table, column in _CHAT_TEXT_COLUMNS:
        if table not in tables:
            continue
        columns = {item["name"] for item in sa.inspect(bind).get_columns(table)}
        if "id" not in columns or column not in columns:
            continue
        last_id = 0
        while True:
            rows = bind.execute(sa.text(
                f'SELECT id, "{column}" FROM "{table}" '
                f'WHERE id > :last_id ORDER BY id LIMIT 500'
            ), {"last_id": last_id}).fetchall()
            if not rows:
                break
            for row_id, value in rows:
                if not isinstance(value, str) or not value:
                    continue
                converted = compress_text(value) if encode else decompress_text(value)
                if converted != value:
                    bind.execute(sa.text(
                        f'UPDATE "{table}" SET "{column}" = :value WHERE id = :id'
                    ), {"value": converted, "id": row_id})
            last_id = rows[-1][0]


def upgrade() -> None:
    bind = op.get_bind()
    _migrate_ai_chat_settings(bind, encode=True)
    _rewrite_chat_text(bind, encode=True)


def downgrade() -> None:
    bind = op.get_bind()
    _migrate_ai_chat_settings(bind, encode=False)
    _rewrite_chat_text(bind, encode=False)
