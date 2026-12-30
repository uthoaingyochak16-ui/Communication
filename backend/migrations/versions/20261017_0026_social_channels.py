"""Support multiple Meta Pages and WhatsApp phone numbers.

Revision ID: 20261017_0026
Revises: 20261016_0025
"""
from alembic import op
import sqlalchemy as sa

from app import vault
from app.config import settings

revision = "20261017_0026"
down_revision = "20261016_0025"
branch_labels = None
depends_on = None


def _legacy_values(connection):
    table = sa.table("app_settings", sa.column("key", sa.String()), sa.column("value", sa.Text()))
    keys = [
        "social_messenger_page_token", "social_whatsapp_token", "social_whatsapp_phone_number_id",
        "social_meta_verify_token", "social_meta_app_secret", "social_meta_graph_version",
    ]
    rows = connection.execute(sa.select(table.c.key, table.c.value).where(table.c.key.in_(keys)))
    stored = {key: vault.decrypt(value or "") for key, value in rows}

    def value(field, env_name):
        return (stored.get(f"social_{field}") or str(getattr(settings, env_name, "") or "")).strip()

    common = {
        "verify_token": value("meta_verify_token", "meta_verify_token"),
        "app_secret": value("meta_app_secret", "meta_app_secret"),
        "graph_version": value("meta_graph_version", "meta_graph_version") or "v21.0",
    }
    messenger_token = value("messenger_page_token", "messenger_page_token")
    whatsapp_token = value("whatsapp_token", "whatsapp_token")
    whatsapp_phone_id = value("whatsapp_phone_number_id", "whatsapp_phone_number_id")
    return [
        {"id": "legacy-messenger", "channel": "messenger", "external_id": None,
         "display_name": "Legacy Messenger (Page ID not set)", "access_token": messenger_token,
         **common, "active": bool(messenger_token or common["verify_token"] or common["app_secret"])},
        {"id": "legacy-whatsapp", "channel": "whatsapp", "external_id": whatsapp_phone_id or None,
         "display_name": "Legacy WhatsApp", "access_token": whatsapp_token,
         **common, "active": bool(whatsapp_token and whatsapp_phone_id)},
    ]


def upgrade() -> None:
    op.create_table(
        "social_channels",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("external_id", sa.String(length=120), nullable=True),
        sa.Column("display_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("access_token", sa.Text(), nullable=False, server_default=""),
        sa.Column("verify_token", sa.Text(), nullable=False, server_default=""),
        sa.Column("app_secret", sa.Text(), nullable=False, server_default=""),
        sa.Column("graph_version", sa.String(length=12), nullable=False, server_default="v21.0"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("legacy", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("channel", "external_id", name="uq_social_channel_type_external"),
    )
    op.create_index("ix_social_channels_channel", "social_channels", ["channel"])
    op.create_index("ix_social_channels_active", "social_channels", ["active"])

    connection = op.get_bind()
    inspector = sa.inspect(connection)
    columns = {item["name"] for item in inspector.get_columns("social_contacts")}
    uniques = {item.get("name") for item in inspector.get_unique_constraints("social_contacts")}
    foreign_keys = {item.get("name") for item in inspector.get_foreign_keys("social_contacts")}
    indexes = {item.get("name") for item in inspector.get_indexes("social_contacts")}
    with op.batch_alter_table("social_contacts") as batch:
        if "uq_social_contact_channel_external" in uniques:
            batch.drop_constraint("uq_social_contact_channel_external", type_="unique")
        if "channel_id" not in columns:
            batch.add_column(sa.Column("channel_id", sa.String(length=32), nullable=True))
        if "fk_social_contacts_channel_id_social_channels" not in foreign_keys:
            batch.create_foreign_key("fk_social_contacts_channel_id_social_channels", "social_channels",
                                     ["channel_id"], ["id"], ondelete="SET NULL")
        if "ix_social_contacts_channel_id" not in indexes:
            batch.create_index("ix_social_contacts_channel_id", ["channel_id"])
        # The inspector snapshot still includes the constraint that was just dropped.
        batch.create_unique_constraint("uq_social_contact_channel_external",
                                       ["channel_id", "channel", "external_id"])

    channels = sa.table(
        "social_channels", sa.column("id", sa.String()), sa.column("channel", sa.String()),
        sa.column("external_id", sa.String()), sa.column("display_name", sa.String()),
        sa.column("access_token", sa.Text()), sa.column("verify_token", sa.Text()),
        sa.column("app_secret", sa.Text()), sa.column("graph_version", sa.String()),
        sa.column("active", sa.Boolean()), sa.column("legacy", sa.Boolean()),
    )
    for channel in _legacy_values(connection):
        connection.execute(channels.insert().values(
            id=channel["id"], channel=channel["channel"], external_id=channel["external_id"],
            display_name=channel["display_name"], access_token=vault.encrypt(channel["access_token"]),
            verify_token=vault.encrypt(channel["verify_token"]), app_secret=vault.encrypt(channel["app_secret"]),
            graph_version=channel["graph_version"], active=channel["active"], legacy=True,
        ))
        connection.execute(sa.text(
            "UPDATE social_contacts SET channel_id=:channel_id WHERE channel=:channel AND channel_id IS NULL"
        ), {"channel_id": channel["id"], "channel": channel["channel"]})


def _upsert_setting(connection, field, label, secret, value):
    params = {"key": f"social_{field}", "label": label, "secret": secret, "value": value or ""}
    result = connection.execute(sa.text(
        "UPDATE app_settings SET label=:label,category='social',is_secret=:secret,value=:value WHERE key=:key"
    ), params)
    if result.rowcount == 0:
        connection.execute(sa.text(
            "INSERT INTO app_settings (key,label,category,is_secret,value) "
            "VALUES (:key,:label,'social',:secret,:value)"
        ), params)


def downgrade() -> None:
    connection = op.get_bind()
    duplicate = connection.execute(sa.text(
        "SELECT 1 FROM social_contacts GROUP BY channel,external_id HAVING COUNT(*) > 1 LIMIT 1"
    )).first()
    if duplicate:
        raise RuntimeError("Cannot downgrade: contacts from multiple channels share a platform user ID")
    rows = connection.execute(sa.text(
        "SELECT channel,external_id,access_token,verify_token,app_secret,graph_version "
        "FROM social_channels ORDER BY legacy DESC,created_at,id"
    )).mappings().all()
    counts = {}
    for row in rows:
        counts[row["channel"]] = counts.get(row["channel"], 0) + 1
    if any(count > 1 for count in counts.values()):
        raise RuntimeError("Cannot downgrade: multiple credentials cannot fit in legacy global settings")

    messenger = next((row for row in rows if row["channel"] == "messenger"), None)
    whatsapp = next((row for row in rows if row["channel"] == "whatsapp"), None)
    if messenger:
        _upsert_setting(connection, "messenger_page_token", "Messenger Page Access Token", True,
                        messenger["access_token"])
    if whatsapp:
        _upsert_setting(connection, "whatsapp_token", "WhatsApp Access Token", True,
                        whatsapp["access_token"])
        _upsert_setting(connection, "whatsapp_phone_number_id", "WhatsApp Phone Number ID", False,
                        whatsapp["external_id"])
    common = messenger or whatsapp
    if common:
        _upsert_setting(connection, "meta_verify_token", "Meta Webhook Verify Token", True,
                        common["verify_token"])
        _upsert_setting(connection, "meta_app_secret", "Meta App Secret", True, common["app_secret"])
        _upsert_setting(connection, "meta_graph_version", "Meta Graph API version", False,
                        common["graph_version"])

    inspector = sa.inspect(connection)
    columns = {item["name"] for item in inspector.get_columns("social_contacts")}
    uniques = {item.get("name") for item in inspector.get_unique_constraints("social_contacts")}
    foreign_keys = {item.get("name") for item in inspector.get_foreign_keys("social_contacts")}
    indexes = {item.get("name") for item in inspector.get_indexes("social_contacts")}
    with op.batch_alter_table("social_contacts") as batch:
        if "uq_social_contact_channel_external" in uniques:
            batch.drop_constraint("uq_social_contact_channel_external", type_="unique")
        if "fk_social_contacts_channel_id_social_channels" in foreign_keys:
            batch.drop_constraint("fk_social_contacts_channel_id_social_channels", type_="foreignkey")
        if "ix_social_contacts_channel_id" in indexes:
            batch.drop_index("ix_social_contacts_channel_id")
        if "channel_id" in columns:
            batch.drop_column("channel_id")
        batch.create_unique_constraint("uq_social_contact_channel_external", ["channel", "external_id"])
    op.drop_index("ix_social_channels_active", table_name="social_channels")
    op.drop_index("ix_social_channels_channel", table_name="social_channels")
    op.drop_table("social_channels")
