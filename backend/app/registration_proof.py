"""Tamper-proof QR for registration cards.

The QR on the success card / downloaded receipt holds a URL
``/verify/<reg_id>?s=<signature>``. The signature is an HMAC of the reg ID
with the server secret, so nobody can make a working QR for a registration
that doesn't exist or edit the ID on a card. Scanning it opens the verify
page, which asks the server and shows VALID / INVALID with the full data.
"""
import base64
import hashlib
import hmac

from .config import settings


def sign(reg_id: str) -> str:
    mac = hmac.new(settings.jwt_secret.encode(), f"qf-reg:{reg_id}".encode(), hashlib.sha256).digest()
    return base64.b32encode(mac[:10]).decode().rstrip("=")  # 16 chars


def sign_payment(tran_id: str) -> str:
    """Proof for the receipt link after the gateway (?tran_id=…&k=…): only the
    browser that was sent back from SSLCommerz can open the full receipt."""
    mac = hmac.new(settings.jwt_secret.encode(), f"qf-pay:{tran_id}".encode(), hashlib.sha256).digest()
    return base64.b32encode(mac[:10]).decode().rstrip("=")


def check_payment(tran_id: str, signature: str) -> bool:
    return bool(signature) and hmac.compare_digest(sign_payment(tran_id), (signature or "").strip().upper())


def check(reg_id: str, signature: str) -> bool:
    return bool(signature) and hmac.compare_digest(sign(reg_id), (signature or "").strip().upper())
