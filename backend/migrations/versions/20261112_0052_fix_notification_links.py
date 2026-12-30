"""Old notification links that opened the wrong page.

* chat / group chat: /admin/ai-chat?tab=chat&c=… went to the AI agent page
  (the redirect dropped the conversation) → /admin/chat?c=…
* new account: /admin/directory (the list) → /admin/users

Revision ID: 20261112_0052
Revises: 20261111_0051
"""
from alembic import op


revision = "20261112_0052"
down_revision = "20261111_0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE notifications SET target_url = replace(target_url, '/admin/ai-chat?tab=chat&', '/admin/chat?') "
               "WHERE target_url LIKE '/admin/ai-chat?tab=chat&%'")
    op.execute("UPDATE notifications SET target_url = '/admin/users' WHERE target_url = '/admin/directory'")


def downgrade() -> None:
    op.execute("UPDATE notifications SET target_url = replace(target_url, '/admin/chat?', '/admin/ai-chat?tab=chat&') "
               "WHERE target_url LIKE '/admin/chat?%'")
