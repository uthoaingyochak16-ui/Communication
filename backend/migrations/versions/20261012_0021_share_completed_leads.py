"""Guests whose task was completed (a communicator already contacted them) are
shared with every group, like guests of global events."""
from alembic import op
import sqlalchemy as sa

revision = "20261012_0021"
down_revision = "20261010_0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO customer_groups (customer_id, group_id, created_at)
        SELECT DISTINCT t.customer_id, '', CURRENT_TIMESTAMP
        FROM tasks t
        WHERE t.customer_id IS NOT NULL AND t.status = 'completed'
          AND NOT EXISTS (SELECT 1 FROM customer_groups cg
                          WHERE cg.customer_id = t.customer_id AND cg.group_id = '')
    """))


def downgrade() -> None:
    pass  # links are harmless to keep
