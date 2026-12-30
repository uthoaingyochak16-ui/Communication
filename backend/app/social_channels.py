"""The Social Inbox channels, in one place.

Adding a channel = one entry in CHANNEL_SPECS (plus a UI entry in
frontend/src/pages/admin/social/socialData.js). Everything that used to
hard-code "messenger" / "whatsapp" - webhook parsing, sending, profile lookup,
channel validation, task labels - reads the spec instead.

`style` says which Meta payload family the channel speaks:
  messenger : entry[].messaging[] events, send to  {id}/messages  with recipient.id
              (Facebook Messenger and Instagram direct messages)
  whatsapp  : entry[].changes[].value.messages[], send to {phone_number_id}/messages
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelSpec:
    key: str
    label: str
    style: str  # messenger | whatsapp
    webhook_object: str  # Meta webhook "object" value
    id_label: str  # what the channel's external id is called in the setup form
    test_fields: str  # Graph fields used by "test connection"
    profile_fields: str = ""  # Graph fields used to look up a sender's name ("" = none)
    needs_external_id_to_send: bool = False
    subscribe_fields: str = ""  # "" = the channel cannot be subscribed from here
    comment_fields: str = ""  # extra webhook fields for post comments (social_comments.py); "" = no comments


CHANNEL_SPECS: dict[str, ChannelSpec] = {
    spec.key: spec
    for spec in (
        ChannelSpec(
            key="messenger", label="Messenger", style="messenger", webhook_object="page",
            id_label="Facebook Page ID", test_fields="name,id", profile_fields="name,profile_pic",
            subscribe_fields="messages,messaging_postbacks,message_reactions,message_reads,message_deliveries,message_echoes",
            comment_fields="feed",
        ),
        ChannelSpec(
            key="whatsapp", label="WhatsApp", style="whatsapp", webhook_object="whatsapp_business_account",
            id_label="WhatsApp Phone Number ID", test_fields="display_phone_number,verified_name",
            needs_external_id_to_send=True,
        ),
        ChannelSpec(
            key="instagram", label="Instagram", style="messenger", webhook_object="instagram",
            id_label="Instagram Business Account ID", test_fields="username,name,id",
            profile_fields="name,username,profile_pic", needs_external_id_to_send=True,
            subscribe_fields="messages,messaging_postbacks,message_reactions,messaging_seen", comment_fields="comments",
        ),
    )
}

CHANNELS: tuple[str, ...] = tuple(CHANNEL_SPECS)  # Messenger first: it is the priority channel
# Inbox channels that are not Meta (their own module, no Graph API, no webhook): Telegram (social_telegram.py)
EXTRA_CHANNELS: dict[str, str] = {"telegram": "Telegram"}
INBOX_CHANNELS: tuple[str, ...] = CHANNELS + tuple(EXTRA_CHANNELS)


def spec_for(channel: str) -> ChannelSpec:
    return CHANNEL_SPECS[channel]


def label_for(channel: str) -> str:
    spec = CHANNEL_SPECS.get(channel)
    return spec.label if spec else EXTRA_CHANNELS.get(channel) or channel.title()


def channel_for_webhook_object(obj: str) -> str | None:
    for spec in CHANNEL_SPECS.values():
        if spec.webhook_object == obj and spec.style == "messenger":
            return spec.key
    return None
