"""Guest profile redesign: parents' names, follow-up cycle flag, attendance,
drop reason.

* customers.father_name / mother_name
* customers.followup_active — False once Dropped (off every due list)
* registrations.attended / attend_count — marked on the guest profile
* tasks.drop_reason — why a follow-up ended the cycle

Revision ID: 20261021_0030
Revises: 20261020_0029
"""
from alembic import op
import sqlalchemy as sa

revision = "20261021_0030"
down_revision = "20261020_0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("father_name", sa.String(), nullable=False, server_default=""))
    op.add_column("customers", sa.Column("mother_name", sa.String(), nullable=False, server_default=""))
    op.add_column("customers", sa.Column("followup_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("registrations", sa.Column("attended", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("registrations", sa.Column("attend_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tasks", sa.Column("drop_reason", sa.Text(), nullable=False, server_default=""))
    # guests already dropped stay out of the follow-up cycle
    op.get_bind().execute(
        sa.text("UPDATE customers SET followup_active = :no, next_following_date = NULL WHERE stage = 'Dropped'"),
        {"no": False},
    )


def downgrade() -> None:
    op.drop_column("tasks", "drop_reason")
    op.drop_column("registrations", "attend_count")
    op.drop_column("registrations", "attended")
    op.drop_column("customers", "followup_active")
    op.drop_column("customers", "mother_name")
    op.drop_column("customers", "father_name")
