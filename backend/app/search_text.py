"""Search helpers shared by the list endpoints.

JSON columns (registration form data, manual lead data, extra fields) used to
be written with Python's default ``ensure_ascii=True``, so Bangla text sits in
the database as ``\\u09a8\\u09be…`` escapes. A plain ``ILIKE '%নাম%'`` on the
JSON text therefore never matched Bangla names. ``json_text_match`` looks for
both spellings: the text as typed (rows written since the engine stores real
UTF-8, see database.py) and its JSON-escaped form (older rows).
"""
from __future__ import annotations

import json
import re

from sqlalchemy import String, cast, or_

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_ESCAPE = "!"


def normalize_term(term: str) -> str:
    """Trim, collapse spaces and turn Bangla digits into ASCII digits."""
    return re.sub(r"\s+", " ", (term or "").strip()).translate(BN_DIGITS)


def like_pattern(text: str) -> str:
    """%text% with LIKE wildcards in the text escaped (escape char "!")."""
    safe = text.replace(_ESCAPE, _ESCAPE * 2).replace("%", f"{_ESCAPE}%").replace("_", f"{_ESCAPE}_")
    return f"%{safe}%"


def ilike(column, text: str):
    return column.ilike(like_pattern(text), escape=_ESCAPE)


def json_text_match(column, term: str):
    """Condition: the JSON column contains `term` (typed or \\u-escaped)."""
    as_text = cast(column, String)
    variants = {term}
    escaped = json.dumps(term, ensure_ascii=True)[1:-1]
    if escaped != term:
        variants.add(escaped)
    raw_digits = (term or "").translate(BN_DIGITS)
    if raw_digits != term:
        variants.add(raw_digits)
    return or_(*[ilike(as_text, v) for v in variants])


def phone_digits(term: str) -> str:
    """The digits of a phone-like search term ("" when it is not phone-like)."""
    ascii_term = normalize_term(term)
    digits = re.sub(r"\D", "", ascii_term)
    if len(digits) >= 4 and len(digits) >= len(re.sub(r"[\s+()-]", "", ascii_term)) - 1:
        return digits
    return ""


def registration_search(registration_model, term: str):
    """Registration rows matching a search box: registration ID, any form
    answer (Bangla too), or the mobile number in any format."""
    from . import contact_keys

    raw = re.sub(r"\s+", " ", (term or "").strip())
    term = normalize_term(term)
    conds = [ilike(registration_model.reg_id, term), json_text_match(registration_model.data, raw)]
    digits = phone_digits(term)
    if digits:
        key = contact_keys.phone_key(digits)
        if key:
            conds.append(registration_model.mobile_key.like(f"%{key}%"))
    return or_(*conds)
