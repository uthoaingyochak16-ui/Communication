"""Minimal SSLCommerz hosted-checkout client.

Store credentials come from the admin-configurable AppSetting rows (category
"payment") with a fallback to the .env values in config.py, mirroring how
SMTP credentials are resolved in routers/public.py.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from . import models
from .config import settings

logger = logging.getLogger(__name__)

LIVE_HOST = "https://securepay.sslcommerz.com"


def _host(is_sandbox: bool) -> str:
    # SSLCOMMERZ_SANDBOX_HOST only exists so the full flow can be rehearsed
    # against a local simulator (scripts/sslcommerz_sim.py); production uses the real hosts.
    return (settings.sslcommerz_sandbox_host.rstrip("/") if is_sandbox else LIVE_HOST)


def _init_url(is_sandbox: bool) -> str:
    return f"{_host(is_sandbox)}/gwprocess/v4/api.php"


def _validation_url(is_sandbox: bool) -> str:
    return f"{_host(is_sandbox)}/validator/api/validationserverAPI.php"


def _transid_url(is_sandbox: bool) -> str:
    return f"{_host(is_sandbox)}/validator/api/merchantTransIDvalidationAPI.php"


def verify_ipn_signature(form: dict[str, Any], store_password: str) -> bool:
    """SSLCommerz signs IPN / success posts: verify_sign = md5 of the fields
    named in verify_key (plus md5(store_passwd)), sorted by name, joined as
    k=v&k=v. A missing signature is not trusted on its own — the server-side
    validation API call stays the real proof."""
    import hashlib

    keys = [k for k in str(form.get("verify_key") or "").split(",") if k]
    sign = str(form.get("verify_sign") or "")
    if not keys or not sign:
        return False
    data = {k: str(form.get(k, "")) for k in keys}
    data["store_passwd"] = hashlib.md5(store_password.encode()).hexdigest()
    raw = "&".join(f"{k}={data[k]}" for k in sorted(data))
    return hashlib.md5(raw.encode()).hexdigest() == sign


def _get_setting(db: Session, key: str) -> str:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    return (row.value if row else "") or ""


def get_credentials(db: Session) -> tuple[str, str, bool]:
    # .strip(): a space copied along with the ID/password makes SSLCommerz
    # answer "Store Credential Error" — a very common setup mistake
    store_id = (_get_setting(db, "sslcommerz_store_id") or settings.sslcommerz_store_id or "").strip()
    store_password = (_get_setting(db, "sslcommerz_store_password") or settings.sslcommerz_store_password or "").strip()
    sandbox_value = _get_setting(db, "sslcommerz_is_sandbox").strip().lower()
    if sandbox_value:
        is_sandbox = sandbox_value in ("true", "1", "yes", "y", "on", "sandbox", "test")
    else:
        # sandbox store IDs from developer.sslcommerz.com look like "xxxx6ab7...": default to sandbox
        is_sandbox = settings.sslcommerz_is_sandbox
    return store_id, store_password, is_sandbox


class SSLCommerzError(RuntimeError):
    pass


def init_session(
    db: Session,
    *,
    tran_id: str,
    amount: int,
    currency: str,
    success_url: str,
    fail_url: str,
    cancel_url: str,
    ipn_url: str,
    customer_name: str,
    customer_email: str,
    customer_phone: str,
    customer_address: str,
    product_name: str,
) -> str:
    """Start a hosted-checkout session and return the GatewayPageURL to redirect to."""
    store_id, store_password, is_sandbox = get_credentials(db)
    if not store_id or not store_password:
        raise SSLCommerzError("পেমেন্ট গেটওয়ে সেট করা নেই — সেটিংস থেকে SSLCommerz Store ID/Password দিন।")

    payload: dict[str, Any] = {
        "store_id": store_id,
        "store_passwd": store_password,
        "total_amount": max(1, int(amount)),
        "currency": currency or "BDT",
        "tran_id": tran_id,
        "success_url": success_url,
        "fail_url": fail_url,
        "cancel_url": cancel_url,
        "ipn_url": ipn_url,
        "cus_name": customer_name or "Guest",
        "cus_email": customer_email or "guest@example.com",
        "cus_add1": (customer_address or "Dhaka")[:100],
        "cus_city": "Dhaka",
        "cus_state": "Dhaka",
        "cus_postcode": "1000",
        "cus_country": "Bangladesh",
        "cus_phone": customer_phone or "01700000000",
        "shipping_method": "NO",
        "num_of_item": 1,
        "product_name": (product_name or "Event Registration")[:100],
        "product_category": "Event",
        "product_profile": "non-physical-goods",
        "emi_option": 0,
        "value_a": tran_id,
    }
    url = _init_url(is_sandbox)
    try:
        response = httpx.post(url, data=payload, timeout=20)
        response.raise_for_status()
        result = response.json()
    except ValueError as exc:  # HTML / non-JSON answer
        logger.warning("SSLCommerz init_session non-JSON reply: %s", exc)
        raise SSLCommerzError("SSLCommerz থেকে অপ্রত্যাশিত উত্তর এসেছে — Sandbox mode ও Store ID মিলিয়ে দেখুন।") from exc
    except httpx.HTTPError as exc:
        logger.warning("SSLCommerz init_session failed: %s", exc)
        raise SSLCommerzError("পেমেন্ট গেটওয়ের সাথে সংযোগ করা যায়নি। আবার চেষ্টা করুন।") from exc

    if result.get("status") != "SUCCESS" or not result.get("GatewayPageURL"):
        logger.warning("SSLCommerz init_session rejected: %s", result)
        raise SSLCommerzError(result.get("failedreason") or "পেমেন্ট সেশন শুরু করা যায়নি।")
    return result["GatewayPageURL"]


def validate_transaction(db: Session, *, val_id: str) -> dict[str, Any]:
    """Server-to-server validation — always call this before trusting a
    success/IPN callback; the browser-side redirect alone is not proof of
    payment."""
    store_id, store_password, is_sandbox = get_credentials(db)
    url = _validation_url(is_sandbox)
    params = {"val_id": val_id, "store_id": store_id, "store_passwd": store_password, "v": 1, "format": "json"}
    try:
        response = httpx.get(url, params=params, timeout=20)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("SSLCommerz validate_transaction failed: %s", exc)
        raise SSLCommerzError("পেমেন্ট যাচাই করা যায়নি।") from exc




def query_by_tran_id(db: Session, *, tran_id: str) -> list[dict[str, Any]]:
    """Asks SSLCommerz directly what happened to one of our transactions.

    Used when the browser redirect or the IPN never reached us (visitor closed
    the tab, bKash app switch, IPN URL not reachable). Returns the list of
    gateway records for this tran_id (usually one); each carries `status`
    (VALID / VALIDATED / FAILED / CANCELLED / PENDING …), `val_id` and `amount`.
    """
    store_id, store_password, is_sandbox = get_credentials(db)
    if not store_id or not store_password:
        raise SSLCommerzError("পেমেন্ট গেটওয়ে সেট করা নেই।")
    url = _transid_url(is_sandbox)
    params = {"tran_id": tran_id, "store_id": store_id, "store_passwd": store_password, "format": "json"}
    try:
        response = httpx.get(url, params=params, timeout=12)
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("SSLCommerz query_by_tran_id failed: %s", exc)
        raise SSLCommerzError("পেমেন্টের অবস্থা জানা যায়নি।") from exc
    elements = result.get("element") or []
    return [e for e in elements if isinstance(e, dict)]



def test_connection(db: Session) -> dict[str, Any]:
    """Settings → Payment → "Test": open a real 10 BDT session with the saved
    credentials and report exactly what SSLCommerz answered."""
    store_id, store_password, is_sandbox = get_credentials(db)
    out: dict[str, Any] = {"mode": "sandbox" if is_sandbox else "live", "store_id": store_id}
    if not store_id or not store_password:
        return {**out, "ok": False, "message": "Store ID / Password দেওয়া নেই।"}
    import uuid

    try:
        url = init_session(
            db, tran_id="QFTEST" + uuid.uuid4().hex[:12], amount=10, currency="BDT",
            success_url="https://example.com/success", fail_url="https://example.com/fail",
            cancel_url="https://example.com/cancel", ipn_url="https://example.com/ipn",
            customer_name="Test", customer_email="test@example.com", customer_phone="01700000000",
            customer_address="Dhaka", product_name="Connection test",
        )
    except SSLCommerzError as exc:
        msg = str(exc)
        hint = ""
        low = msg.lower()
        if "credential" in low or "store" in low:
            hint = " — Store ID/Password ও Sandbox mode মিলিয়ে দেখুন (sandbox store-এর জন্য Sandbox = true)।"
        elif "সংযোগ" in msg:
            hint = " — এই সার্ভার থেকে sslcommerz.com-এ ইন্টারনেট সংযোগ যাচ্ছে না (firewall দেখুন)।"
        return {**out, "ok": False, "message": msg + hint}
    return {**out, "ok": True, "message": "সংযোগ সফল — SSLCommerz পেমেন্ট পেজ খুলছে।", "gateway_url": url}
