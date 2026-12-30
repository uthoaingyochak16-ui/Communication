"""Normalized phone / e-mail keys used to recognise the same guest across
events, whatever format the number was typed in. No app imports here, so
models.py and migrations can use it freely."""

import re

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# helpline pre-filled on a new event when no earlier event has one set
DEFAULT_HELPLINE = "+8801335138633"


def phone_key(raw: object) -> str:
    """Digits only, without the +880 / 880 / 00880 country code or leading 0:
    "+880 1712-345678", "01712345678" and "1712345678" → "1712345678"."""
    digits = re.sub(r"\D", "", str(raw or "").translate(BN_DIGITS))
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("880") and len(digits) > 10:
        digits = digits[3:]
    return digits.lstrip("0")


def email_key(raw: object) -> str:
    return str(raw or "").strip().lower()


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[A-Za-z]{2,}$")


def valid_phone(raw: object) -> bool:
    """A Bangladeshi mobile (01[3-9] + 8 digits, with or without +880), or an
    international number written with + / 00 and 8–15 digits."""
    text = str(raw or "").translate(BN_DIGITS).strip()
    if not re.fullmatch(r"[+\d\s().-]+", text):
        return False
    key = phone_key(text)
    if re.fullmatch(r"1[3-9]\d{8}", key):
        return True
    digits = re.sub(r"\D", "", text)
    international = text.startswith("+") or digits.startswith("00")
    return international and not digits.lstrip("0").startswith("880") and 8 <= len(digits.lstrip("0")) <= 15


def valid_email(raw: object) -> bool:
    text = str(raw or "").strip()
    return len(text) <= 254 and bool(_EMAIL_RE.match(text))


# same wording as frontend/src/utils/contactValidation.js
PHONE_HINT = "সঠিক মোবাইল নম্বর দিন (যেমন 01XXXXXXXXX)"
EMAIL_HINT = "সঠিক ইমেইল ঠিকানা দিন (যেমন name@example.com)"


def contact_error(phone: object = None, email: object = None) -> str:
    """The message to show for a typed (non-empty) phone / e-mail that is not
    valid, or "" when everything given is fine. Empty values are left to the
    caller's own "required" check."""
    if phone is not None and str(phone).strip() and not valid_phone(phone):
        return PHONE_HINT
    if email is not None and str(email).strip() and not valid_email(email):
        return EMAIL_HINT
    return ""
