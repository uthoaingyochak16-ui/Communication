"""Link a social lead to the Task it was pushed to, so it can only be sent once."""
import sqlalchemy as sa
from alembic import op

revision = "20260923_0007"
down_revision = "20260922_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = {c["name"] for c in inspector.get_columns("social_contacts")}
    if "task_id" not in existing:
        op.add_column("social_contacts", sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("social_contacts")}
    if "task_id" in existing:
        with op.batch_alter_table("social_contacts") as batch:
            batch.drop_column("task_id")
