"""Backfill for group ownership of guests and project-less tasks (v15).

Used by the Alembic migration 20261010_0020 and by the development
auto-initializer. Idempotent: running it again only adds missing links.

* customer_groups: every guest is linked to the group of each event they
  registered in ("" for global events), to the group of any event/owner of
  their tasks, and guests with no link at all get "" (shared globally, as
  they were before).
* tasks.group_id for tasks without an event: the first group of the person
  who created the task (or the assignee), when they belong to one.
"""
from sqlalchemy import text

STATEMENTS = [
    # guests of events → that event's group ("" = global event)
    """
    INSERT INTO customer_groups (customer_id, group_id, created_at)
    SELECT DISTINCT r.customer_id, COALESCE(p.group_id, ''), CURRENT_TIMESTAMP
    FROM registrations r JOIN projects p ON p.id = r.project_id
    WHERE r.customer_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM customer_groups cg
                      WHERE cg.customer_id = r.customer_id AND cg.group_id = COALESCE(p.group_id, ''))
    """,
    # project-less tasks: owner group from the creator's (or assignee's) first membership
    """
    UPDATE tasks SET group_id = (
        SELECT gm.group_id FROM group_members gm
        WHERE gm.user_id = COALESCE(tasks.created_by, tasks.assigned_to)
        ORDER BY gm.group_id LIMIT 1)
    WHERE tasks.project_id IS NULL AND tasks.group_id IS NULL
      AND COALESCE(tasks.created_by, tasks.assigned_to) IS NOT NULL
    """,
    # guests of those tasks → the task's group
    """
    INSERT INTO customer_groups (customer_id, group_id, created_at)
    SELECT DISTINCT t.customer_id, t.group_id, CURRENT_TIMESTAMP
    FROM tasks t
    WHERE t.customer_id IS NOT NULL AND t.project_id IS NULL AND t.group_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM customer_groups cg
                      WHERE cg.customer_id = t.customer_id AND cg.group_id = t.group_id)
    """,
    # (guests with a completed task are no longer shared with every group —
    # see migration 20261103_0043: each group sees only its own entries)
    # everyone else stays visible as before (global)
    """
    INSERT INTO customer_groups (customer_id, group_id, created_at)
    SELECT c.id, '', CURRENT_TIMESTAMP FROM customers c
    WHERE NOT EXISTS (SELECT 1 FROM customer_groups cg WHERE cg.customer_id = c.id)
    """,
]


def run(connection) -> None:
    for statement in STATEMENTS:
        connection.execute(text(statement))
