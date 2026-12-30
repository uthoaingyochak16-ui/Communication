"""Several attachments in one chat message (one bubble)."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0057"
down_revision = "20261116_0056"
branch_labels = None
depends_on = None

def upgrade():
    for table in ("chat_messages", "group_messages"):
        op.add_column(table, sa.Column("attachments", sa.JSON(), nullable=True))

def downgrade():
    for table in ("chat_messages", "group_messages"):
        op.drop_column(table, "attachments")
