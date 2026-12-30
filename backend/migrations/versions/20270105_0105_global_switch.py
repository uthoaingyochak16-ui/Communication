"""The "সব গ্রুপ (Global)" switch for guests (user's rule: global only by an explicit switch, never by itself).

* social_guests.is_global (bool, server default true). Existing data keeps what it had: a guest nobody is assigned
  to was global → on; an assigned guest → off.
* CRM guests: global = a customer_groups row with group_id "" (already the marker). A guest that belongs to NO group
  and was reachable only through a task / event without a group gets that row now, so it stays shared (user's choice
  "Global thakuk"). A guest of a group is NOT made global (that was the leak: a group-less task opened another
  group's guest). The ids added are kept in app_settings so the downgrade removes only them.

Additive and idempotent; working downgrade.

Revision ID: 20270105_0105
Revises: 20270104_0104
"""
import json

from alembic import op
import sqlalchemy as sa


revision = "20270105_0105"
down_revision = "20270104_0104"
branch_labels = None
depends_on = None

MARK = "migration_0105_global_customers"


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    if table not in _tables():
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    if "social_guests" in _tables() and "is_global" not in _columns("social_guests"):
        op.add_column("social_guests", sa.Column("is_global", sa.Boolean(), nullable=False, server_default=sa.true()))
        bind.execute(sa.text("UPDATE social_guests SET is_global = :f WHERE assigned_to IS NOT NULL"), {"f": False})

    need = {"customer_groups", "tasks", "projects", "app_settings"}
    if not need <= _tables():
        return
    if bind.execute(sa.text("SELECT 1 FROM app_settings WHERE key = :k"), {"k": MARK}).first() is not None:
        return  # already done
    rows = bind.execute(sa.text(
        "SELECT DISTINCT t.customer_id FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
        "WHERE t.customer_id IS NOT NULL "
        "AND ((t.project_id IS NULL AND t.group_id IS NULL) OR (t.project_id IS NOT NULL AND p.group_id IS NULL)) "
        "AND NOT EXISTS (SELECT 1 FROM customer_groups cg WHERE cg.customer_id = t.customer_id)"
    )).fetchall()
    added = [r[0] for r in rows]
    for cid in added:
        bind.execute(sa.text("INSERT INTO customer_groups (customer_id, group_id, created_at) VALUES (:c, '', CURRENT_TIMESTAMP)"),
                     {"c": cid})
    bind.execute(sa.text(
        "INSERT INTO app_settings (key, label, category, is_secret, value) VALUES (:k, :l, 'other', :s, :v)"),
        {"k": MARK, "l": "Migration 0105: guests made global", "s": False, "v": json.dumps(added)})


def downgrade() -> None:
    bind = op.get_bind()
    if "app_settings" in _tables():
        row = bind.execute(sa.text("SELECT value FROM app_settings WHERE key = :k"), {"k": MARK}).first()
        if row is not None:
            for cid in json.loads(row[0] or "[]"):
                bind.execute(sa.text("DELETE FROM customer_groups WHERE customer_id = :c AND group_id = ''"), {"c": cid})
            bind.execute(sa.text("DELETE FROM app_settings WHERE key = :k"), {"k": MARK})
    if "is_global" in _columns("social_guests"):
        op.drop_column("social_guests", "is_global")
