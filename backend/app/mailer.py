"""Outgoing email (SMTP) for the whole app.

- `send_email(to, subject, html, cc)`  -> (ok, error): one message, one connection.
- `SMTPSession`                         : reuse one connection for many messages
                                          (bulk / workflow sends), reconnecting every
                                          `per_connection` messages.
- `classify_smtp_error(exc)`            -> (reason, retryable) for reports.

SMTP settings come from AppSetting rows (Settings → Email):
email_smtp_host / _port / _user / _password, email_from_name, email_from_address.
"""
from __future__ import annotations

import html as _html
import ipaddress
import mimetypes
import os
import logging
import re
import smtplib
import ssl
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email import encoders
from email.utils import formataddr, formatdate, make_msgid

from . import models
from .database import SessionLocal

logger = logging.getLogger(__name__)


class MailConfigError(ValueError):
    """SMTP settings are missing or invalid (message is user-facing, Bengali)."""


@dataclass
class SMTPConfig:
    host: str
    port: int
    user: str
    password: str
    from_name: str
    from_address: str


def _setting(db, key: str) -> str:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    return (row.value if row else "") or ""


def smtp_is_local(host: str) -> bool:
    """A relay on this machine / private network may run without TLS."""
    h = (host or "").strip().lower()
    if h in ("localhost", "mailhog", "mailpit", "postfix", "smtp-relay"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def load_config(db=None) -> SMTPConfig:
    """Reads Settings → Email. Raises MailConfigError with a readable message."""
    own = db is None
    db = db or SessionLocal()
    try:
        from .vault import reveal_setting  # encrypted secrets (falls back to plain)

        host = _setting(db, "email_smtp_host").strip()
        try:
            port = int((_setting(db, "email_smtp_port") or "587").strip() or 587)
        except ValueError as exc:
            raise MailConfigError("SMTP Port একটি সংখ্যা হতে হবে (যেমন 587 বা 465)।") from exc
        user = _setting(db, "email_smtp_user").strip()
        password = (reveal_setting(db, "email_smtp_password") or "").strip()
        if "gmail" in host.lower():
            password = password.replace(" ", "")  # app passwords are shown with spaces
        from_name = (_setting(db, "email_from_name") or "Quantum Method").strip()
        from_address = _setting(db, "email_from_address").strip() or user
    finally:
        if own:
            db.close()
    if not host:
        raise MailConfigError("SMTP Host পূরণ করুন।")
    if not from_address or "@" not in from_address:
        raise MailConfigError("প্রেরকের ইমেইল (বা SMTP User হিসেবে একটি ইমেইল) দিন।")
    if bool(user) != bool(password):
        raise MailConfigError("SMTP User এবং Password — দুটোই পূরণ করুন।")
    # Gmail only accepts the full address as the login; a bare name fails every time,
    # and repeated failed logins make Gmail block this network for a while
    if user and "@" not in user and ("gmail" in host.lower() or "googlemail" in host.lower()):
        raise MailConfigError("Gmail-এ SMTP User হিসেবে পুরো Gmail ঠিকানা দিন (যেমন name@gmail.com) — শুধু নাম নয়।")
    return SMTPConfig(host, port, user, password, from_name, from_address)


def html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", html or "")
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|h[1-6]|li)>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = _html.unescape(text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def build_message(cfg: SMTPConfig, to: str, subject: str, html: str, cc: list[str] | None = None,
                  headers: dict[str, str] | None = None,
                  attachments: list[dict[str, str]] | None = None) -> tuple[MIMEMultipart, list[str]]:
    """Returns (message, all_recipients)."""
    alternative = MIMEMultipart("alternative")
    alternative.attach(MIMEText(html_to_text(html), "plain", "utf-8"))
    alternative.attach(MIMEText(html, "html", "utf-8"))
    msg = MIMEMultipart("mixed") if attachments else alternative
    if attachments:
        msg.attach(alternative)
    msg["Subject"] = " ".join((subject or "").split())  # no header injection / folding
    msg["From"] = formataddr((cfg.from_name, cfg.from_address))
    msg["To"] = to
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=cfg.from_address.split("@")[-1] or None)
    if cfg.user and cfg.user != cfg.from_address and "@" in cfg.user:
        msg["Reply-To"] = cfg.from_address
    clean_cc = list(dict.fromkeys(
        e.strip().lower() for e in (cc or []) if e and "@" in e and e.strip().lower() != to.lower()
    ))
    if clean_cc:
        msg["Cc"] = ", ".join(clean_cc)
    for k, v in (headers or {}).items():
        msg[k] = v
    for item in attachments or []:
        path = item["path"]
        name = os.path.basename((item.get("name") or os.path.basename(path)).replace("\\", "/"))
        name = name.replace("\r", "").replace("\n", "")[:255] or "attachment"
        mime = (item.get("mime") or mimetypes.guess_type(name)[0] or "application/octet-stream").split("/", 1)
        if len(mime) != 2 or not all(re.fullmatch(r"[A-Za-z0-9!#$&^_.+-]+", part) for part in mime):
            mime = ["application", "octet-stream"]
        part = MIMEBase(mime[0], mime[1])
        if item.get("content") is not None:  # already read (a chat file may be stored gzipped)
            part.set_payload(item["content"])
        else:
            with open(path, "rb") as file:
                part.set_payload(file.read())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment", filename=name)
        msg.attach(part)
    return msg, [to, *clean_cc]


class SMTPLoginDropped(smtplib.SMTPServerDisconnected):
    """The server hung up while we were logging in (not a normal 535 "wrong password")."""


LOGIN_DROPPED_REASON = (
    "লগইনের সময় SMTP সার্ভার সংযোগ কেটে দিয়েছে। Gmail হলে: SMTP User-এ পুরো Gmail ঠিকানা এবং "
    "16 অক্ষরের App Password দিন। বারবার ভুল লগইনের পর Gmail কিছুক্ষণ (কয়েক ঘণ্টা পর্যন্ত) এই নেটওয়ার্ক "
    "থেকে লগইন বন্ধ রাখে — সেটিংস ঠিক করে কিছুক্ষণ পরে আবার পরীক্ষা করুন।"
)


def classify_smtp_error(exc: BaseException) -> tuple[str, bool]:
    """(Bengali reason, retryable?) — no AI needed to explain a failed send."""
    if isinstance(exc, MailConfigError):
        return str(exc), False
    if isinstance(exc, SMTPLoginDropped):
        return LOGIN_DROPPED_REASON, True
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "SMTP লগইন ব্যর্থ। ইমেইল/User এবং App Password সঠিক কি না দেখুন (Gmail হলে 2-Step চালু করে App Password দিন)।", False
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "প্রাপকের ঠিকানা SMTP সার্ভার গ্রহণ করেনি (ঠিকানা ভুল বা নেই)।", False
    code = getattr(exc, "smtp_code", None)
    if isinstance(code, int):
        if 400 <= code < 500:
            return f"SMTP সার্ভার সাময়িকভাবে গ্রহণ করেনি ({code}) — পরে আবার চেষ্টা হবে।", True
        if code in (550, 551, 553):
            return f"প্রাপকের মেইলবক্স পাওয়া যায়নি ({code})।", False
        if code == 552:
            return "প্রাপকের মেইলবক্স ভর্তি অথবা মেসেজ অনেক বড় (552)।", False
        if code == 554:
            return "SMTP সার্ভার মেসেজটি প্রত্যাখ্যান করেছে (554, spam/policy)।", False
    if isinstance(exc, ssl.SSLError):
        return f"SSL/TLS ব্যর্থ ({exc})। Port 465 হলে SSL, 587 হলে STARTTLS — সঠিক port দিন।", False
    if isinstance(exc, (smtplib.SMTPServerDisconnected, TimeoutError, ConnectionError, OSError)):
        return f"SMTP সার্ভারের সাথে সংযোগ হয়নি: {exc}", True
    return f"SMTP সংযোগ/পাঠানো ব্যর্থ: {exc}", False


class SMTPSession:
    """Reusable connection:  with SMTPSession() as s: s.send(to, subject, html)"""

    def __init__(self, cfg: SMTPConfig | None = None, per_connection: int = 50):
        self.cfg = cfg or load_config()
        self.per_connection = per_connection
        self._smtp: smtplib.SMTP | None = None
        self._count = 0

    def _connect(self) -> None:
        cfg = self.cfg
        context = ssl.create_default_context()
        if cfg.port == 465:
            smtp = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=20, context=context)
        else:
            smtp = smtplib.SMTP(cfg.host, cfg.port, timeout=20)
            smtp.ehlo()
            if smtp.has_extn("starttls"):
                smtp.starttls(context=context)
                smtp.ehlo()
            elif not smtp_is_local(cfg.host):
                smtp.close()
                raise MailConfigError("SMTP সার্ভার TLS (STARTTLS) সমর্থন করে না — Port 587 (TLS) বা 465 (SSL) ব্যবহার করুন।")
        if cfg.user:
            try:
                smtp.login(cfg.user, cfg.password)
            except smtplib.SMTPServerDisconnected as exc:
                raise SMTPLoginDropped(str(exc)) from exc
        self._smtp = smtp
        self._count = 0

    def close(self) -> None:
        if self._smtp is not None:
            try:
                self._smtp.quit()
            except Exception:  # noqa: BLE001 - closing a dead connection
                pass
            self._smtp = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def send(self, to: str, subject: str, html: str, cc: list[str] | None = None,
             headers: dict[str, str] | None = None,
             attachments: list[dict[str, str]] | None = None) -> None:
        """Raises on failure — use classify_smtp_error() for the reason."""
        to = (to or "").strip()
        if not to or "@" not in to:
            raise smtplib.SMTPRecipientsRefused({to: (550, b"invalid address")})
        if self._smtp is None or self._count >= self.per_connection:
            self.close()
            self._connect()
        msg, rcpts = build_message(self.cfg, to, subject, html, cc, headers, attachments)
        try:
            self._smtp.sendmail(self.cfg.from_address, rcpts, msg.as_string())
        except smtplib.SMTPServerDisconnected:
            self._connect()  # one silent reconnect
            self._smtp.sendmail(self.cfg.from_address, rcpts, msg.as_string())
        self._count += 1


def send_email(to: str, subject: str, html: str, cc: list[str] | None = None,
               attachments: list[dict[str, str]] | None = None) -> tuple[bool, str]:
    """One message. Returns (sent, user-facing error)."""
    try:
        with SMTPSession(per_connection=1) as s:
            s.send(to, subject, html, cc, attachments=attachments)
        return True, ""
    except Exception as exc:  # noqa: BLE001 - every failure is reported, not raised
        reason, _ = classify_smtp_error(exc)
        logger.warning("Email to %s failed: %s", to, exc)
        return False, reason
