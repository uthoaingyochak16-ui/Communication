"""উত্তর যাচাই (AI reply review): a reviewer marks each AI reply pass / fail with the FIRST failure's category and a note.

* social_ai_logs.review_category  String(30), nullable
* social_ai_logs.review_note      Text, nullable
* social_ai_logs.reviewed_at      DateTime, nullable

The verdict itself stays in the existing social_ai_logs.feedback (good | bad). Additive and idempotent; working downgrade.

Revision ID: 20270109_0109
Revises: 20270108_0108
"""
from alembic import op
import sqlalchemy as sa


revision = "20270109_0109"
down_revision = "20270108_0108"
branch_labels = None
depends_on = None

TABLE = "social_ai_logs"
NEW = (
    ("review_category", sa.String(30)),
    ("review_note", sa.Text()),
    ("reviewed_at", sa.DateTime()),
)


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    cols = _columns()
    if not cols:
        return
    for name, kind in NEW:
        if name not in cols:
            op.add_column(TABLE, sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    cols = _columns()
    drop = [name for name, _ in NEW if name in cols]
    if drop:
        with op.batch_alter_table(TABLE) as batch:
            for name in drop:
                batch.drop_column(name)
