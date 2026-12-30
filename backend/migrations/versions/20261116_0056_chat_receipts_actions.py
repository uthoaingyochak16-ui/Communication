"""Chat delivery acknowledgements, edits, tombstones and reactions."""
from alembic import op
import sqlalchemy as sa

revision = "20261116_0056"
down_revision = "20261115_0055"
branch_labels = None
depends_on = None

def upgrade():
    for table in ("chat_messages", "group_messages"):
        for name in ("edited_at", "deleted_at"):
            op.add_column(table, sa.Column(name, sa.DateTime(), nullable=True))
        op.add_column(table, sa.Column("reactions", sa.JSON(), nullable=True))
    op.add_column("chat_messages", sa.Column("delivered_at", sa.DateTime(), nullable=True))
    op.add_column("group_messages", sa.Column("receipts", sa.JSON(), nullable=True))

def downgrade():
    op.drop_column("group_messages", "receipts")
    op.drop_column("chat_messages", "delivered_at")
    for table in ("chat_messages", "group_messages"):
        for name in ("reactions", "deleted_at", "edited_at"):
            op.drop_column(table, name)
