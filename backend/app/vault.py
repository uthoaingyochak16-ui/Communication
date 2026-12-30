"""Secret storage + leak protection.

1. Encryption at rest: every `AppSetting` row with `is_secret=True` (SMTP password,
   SSLCommerz password, Meta/WhatsApp tokens, AI API key, SIP passwords …) is stored
   as ``enc:v1:<fernet token>`` when ``VAULT_MASTER_KEY`` is set. Decryption is
   transparent (SQLAlchemy load / flush events), so existing code keeps reading
   ``row.value``. Without a master key everything works as before (plain text) and
   a warning is logged in production.

2. Output scanner: ``scan_text()`` redacts secret-looking strings and any secret
   value this process has decrypted, before text is sent to an LLM, shown in chat,
   written to the agent audit log, or put in a notification / email.

The master key lives only in the environment (never in the DB):
    VAULT_MASTER_KEY=<any long random string>   # e.g. `openssl rand -base64 32`
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import threading

from sqlalchemy import event
from sqlalchemy.orm.attributes import set_committed_value

logger = logging.getLogger(__name__)

PREFIX = "enc:v1:"
_fernet = None
_fernet_key_src = None
_seen_lock = threading.Lock()
_seen_secrets: set[str] = set()  # decrypted values known to this process (for the scanner)


def _get_fernet():
    global _fernet, _fernet_key_src
    raw = os.environ.get("VAULT_MASTER_KEY", "")
    if not raw:  # also from the .env file read by config.py
        from .config import settings
        raw = settings.vault_master_key or ""
    if raw != _fernet_key_src:
        _fernet_key_src = raw
        if not raw:
            _fernet = None
        else:
            from cryptography.fernet import Fernet

            key = base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest())
            _fernet = Fernet(key)
    return _fernet


def enabled() -> bool:
    return _get_fernet() is not None


def _remember(value: str) -> None:
    if value and len(value) >= 6:
        with _seen_lock:
            if len(_seen_secrets) > 500:
                _seen_secrets.clear()
            _seen_secrets.add(value)


def encrypt(value: str) -> str:
    f = _get_fernet()
    if f is None or not value or value.startswith(PREFIX):
        return value
    return PREFIX + f.encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    if not value or not value.startswith(PREFIX):
        return value
    f = _get_fernet()
    if f is None:
        logger.error("Encrypted secret found but VAULT_MASTER_KEY is not set")
        return ""
    try:
        plain = f.decrypt(value[len(PREFIX):].encode()).decode()
    except Exception:  # noqa: BLE001 - wrong key / corrupted
        logger.error("Could not decrypt a secret setting (wrong VAULT_MASTER_KEY?)")
        return ""
    _remember(plain)
    return plain


def reveal_setting(db, key: str) -> str:
    """Plain value of a setting (secret or not)."""
    from . import models

    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    return decrypt(row.value or "") if row else ""


def install(models_module) -> None:
    """Hook AppSetting so secret values are encrypted in the DB and plain in Python."""
    AppSetting = models_module.AppSetting

    @event.listens_for(AppSetting, "load")
    def _on_load(target, _ctx):  # noqa: ANN001
        if target.value and target.value.startswith(PREFIX):
            set_committed_value(target, "value", decrypt(target.value))
        elif target.is_secret and target.value:
            _remember(target.value)

    @event.listens_for(AppSetting, "refresh")
    def _on_refresh(target, _ctx, _attrs):  # noqa: ANN001
        _on_load(target, _ctx)

    def _before(_mapper, _conn, target):  # noqa: ANN001
        if target.is_secret and target.value and enabled():
            target._plain_value = target.value
            _remember(target.value)
            target.value = encrypt(target.value)

    def _after(_mapper, _conn, target):  # noqa: ANN001
        plain = getattr(target, "_plain_value", None)
        if plain is not None:
            set_committed_value(target, "value", plain)
            del target._plain_value

    event.listen(AppSetting, "before_insert", _before)
    event.listen(AppSetting, "before_update", _before)
    event.listen(AppSetting, "after_insert", _after)
    event.listen(AppSetting, "after_update", _after)


def encrypt_existing(db) -> int:
    """One-time / startup: encrypt plain secret rows already in the DB."""
    from . import models

    if not enabled():
        return 0
    n = 0
    for row in db.query(models.AppSetting).filter(models.AppSetting.is_secret.is_(True)).all():
        # row.value is plain in Python; the DB copy may still be plain
        raw = db.execute(
            models.AppSetting.__table__.select().with_only_columns(models.AppSetting.__table__.c.value)
            .where(models.AppSetting.__table__.c.key == row.key)
        ).scalar()
        if raw and not str(raw).startswith(PREFIX):
            db.execute(
                models.AppSetting.__table__.update()
                .where(models.AppSetting.__table__.c.key == row.key)
                .values(value=encrypt(str(raw)))
            )
            n += 1
    db.commit()
    return n


# ---------------------------------------------------------------- scanner
SECRET_PATTERNS = [
    re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}"),          # Anthropic / OpenAI keys
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),                           # Google API key
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),  # JWT
    re.compile(r"\bEAA[A-Za-z0-9]{40,}\b"),                          # Meta access token
    re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}\b"),                 # Slack
    re.compile(r"\bqf_[A-Za-z0-9_\-]{24,}\b"),                       # our partner API keys
    re.compile(r"(?i)(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*[\"']?[^\s\"']{6,}"),
]
REDACTED = "[REDACTED]"


def scan_text(text: str) -> tuple[str, bool]:
    """Returns (clean_text, found_something). Never raises."""
    if not text:
        return text, False
    found = False
    with _seen_lock:
        known = sorted(_seen_secrets, key=len, reverse=True)
    for secret in known:
        if secret in text:
            text = text.replace(secret, REDACTED)
            found = True
    for pattern in SECRET_PATTERNS:
        new = pattern.sub(REDACTED, text)
        if new != text:
            found = True
            text = new
    if found:
        logger.warning("Secret-like content redacted from agent output")
    return text, found
