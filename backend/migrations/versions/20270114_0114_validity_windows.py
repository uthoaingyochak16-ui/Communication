"""Validity windows (user, 21 Dec 2026: "ekta data er sathe date thakbe. se date porjonto valid, er pore wrong data").

* ai_lessons, knowledge_sheet_rows, knowledge_variables: valid_from / valid_to (nullable DateTime; empty = always valid,
  so nothing changes for the guest AI on deploy — every existing row stays "always valid" until someone adds a date)
* knowledge_variables: next_value / next_value_from (a new value entered in advance takes over by itself on its date)

Additive and idempotent (each column only when missing); working downgrade (drops only these columns).

Revision ID: 20270114_0114
Revises: 20270113_0113
"""
from alembic import op
import sqlalchemy as sa


revision = "20270114_0114"
down_revision = "20270113_0113"
branch_labels = None
depends_on = None

COLUMNS = {
    "ai_lessons": [("valid_from", sa.DateTime()), ("valid_to", sa.DateTime())],
    "knowledge_sheet_rows": [("valid_from", sa.DateTime()), ("valid_to", sa.DateTime())],
    "knowledge_variables": [("valid_from", sa.DateTime()), ("valid_to", sa.DateTime()), ("next_value", sa.Text()),
                            ("next_value_from", sa.DateTime())],
}


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table, columns in COLUMNS.items():
        if table not in tables:
            continue
        have = {c["name"] for c in inspector.get_columns(table)}
        for name, kind in columns:
            if name not in have:
                op.add_column(table, sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table, columns in COLUMNS.items():
        if table not in tables:
            continue
        have = {c["name"] for c in inspector.get_columns(table)}
        with op.batch_alter_table(table) as batch:
            for name, _kind in reversed(columns):
                if name in have:
                    batch.drop_column(name)
