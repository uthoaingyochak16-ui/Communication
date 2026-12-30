"""Group data isolation + program / report additions.

* customer_groups: guests that became "shared with every group" only because
  one of their tasks was completed (migration 0021) lose that global link
  again — when they still belong to at least one group and never registered
  for a global event. Guests of global events, partner leads and guests with
  no other group keep the global link, so nobody loses a guest.
* projects.published_at: when the program was (last) published. Programs
  that are already published get their last update time.
* registrations.entered_by: the staff member whose share link / import added
  the registration ("who added how many" on the program list).
* daily_reports.extra_data: answers to the extra report fields.

Revision ID: 20261103_0043
Revises: 20261102_0042
"""
from alembic import op
import sqlalchemy as sa


revision = "20261103_0043"
down_revision = "20261102_0042"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(c["name"] == column for c in inspector.get_columns(table))


def _has_index(table: str, name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(i["name"] == name for i in inspector.get_indexes(table))


def upgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM customer_groups
        WHERE group_id = ''
          AND EXISTS (SELECT 1 FROM customer_groups other
                      WHERE other.customer_id = customer_groups.customer_id AND other.group_id <> '')
          AND NOT EXISTS (SELECT 1 FROM registrations r JOIN projects p ON p.id = r.project_id
                          WHERE r.customer_id = customer_groups.customer_id AND p.group_id IS NULL)
          AND NOT EXISTS (SELECT 1 FROM tasks t
                          WHERE t.customer_id = customer_groups.customer_id
                            AND t.project_id IS NULL AND t.group_id IS NULL)
    """))

    if not _has_column("projects", "published_at"):
        op.add_column("projects", sa.Column("published_at", sa.DateTime(), nullable=True))
        op.execute(sa.text(
            "UPDATE projects SET published_at = COALESCE(updated_at, created_at) WHERE published = true"
        ))

    if not _has_column("registrations", "entered_by"):
        op.add_column("registrations", sa.Column("entered_by", sa.String(), nullable=True))
    if not _has_index("registrations", "ix_registrations_entered_by"):
        op.create_index("ix_registrations_entered_by", "registrations", ["entered_by"])

    if not _has_column("daily_reports", "extra_data"):
        op.add_column("daily_reports", sa.Column("extra_data", sa.JSON(), nullable=True))


def downgrade() -> None:
    if _has_column("daily_reports", "extra_data"):
        op.drop_column("daily_reports", "extra_data")
    if _has_index("registrations", "ix_registrations_entered_by"):
        op.drop_index("ix_registrations_entered_by", table_name="registrations")
    if _has_column("registrations", "entered_by"):
        op.drop_column("registrations", "entered_by")
    if _has_column("projects", "published_at"):
        op.drop_column("projects", "published_at")
    # the removed global guest links are not restored (isolation is the intent)
