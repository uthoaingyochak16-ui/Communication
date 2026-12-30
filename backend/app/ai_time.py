"""The AI's clock: what "today" is, and where every date in its data stands relative to it.

The model is bad at date arithmetic ("is 2026-11-13 this week? has 2026-11-05 passed?"). So before it answers, the
data it reads is marked by the server, which knows the time: each date gets "(আজ)", "(আগামীকাল)", "(৫ দিন পর)",
"(চলছে)" or "(শেষ — আর অফার করবেন না)". No model call, no cost.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from .models import bd_now

_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
_DAYS = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
_MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর",
           "নভেম্বর", "ডিসেম্বর"]
_ISO = r"(\d{4})-(\d{2})-(\d{2})"
# "2026-11-27 থেকে 2026-11-28" / "2026-11-27 - 2026-11-28" / "2026-11-27 to 2026-11-28" first, then single dates
_RANGE = re.compile(_ISO + r"(\s*(?:থেকে|to|-|–|—)\s*)" + _ISO)
_SINGLE = re.compile(r"(?<![\d-])" + _ISO + r"(?![\d-])")


def bn(n: int) -> str:
    return str(n).translate(_BN_DIGITS)


def bangla_date(d: date) -> str:
    return f"{bn(d.day)} {_MONTHS[d.month - 1]} {bn(d.year)}"


def _when(start: date, end: Optional[date], today: date) -> str:
    end = end or start
    if end < today:
        return "শেষ হয়ে গেছে — আর অফার করবেন না"
    if start <= today <= end and start != end:
        return "চলছে"
    days = (start - today).days
    if days == 0:
        return "আজ"
    if days == 1:
        return "আগামীকাল"
    if days < 7:
        return f"{bn(days)} দিন পর, {_DAYS[start.weekday()]}"
    if days < 31:
        return f"{bn(days)} দিন পর"
    return f"প্রায় {bn(round(days / 30))} মাস পর"


def _to_date(y: str, m: str, d: str) -> Optional[date]:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def annotate(text: str, today: Optional[date] = None) -> str:
    """Every ISO date / date range in `text` followed by where it stands from today."""
    if not text:
        return text
    today = today or bd_now().date()
    out, pos = [], 0
    ranges = [(m.start(), m.end(), _to_date(*m.group(1, 2, 3)), _to_date(*m.group(5, 6, 7))) for m in _RANGE.finditer(text)]
    singles = [(m.start(), m.end(), _to_date(*m.group(1, 2, 3)), None) for m in _SINGLE.finditer(text)
               if not any(a <= m.start() < b for a, b, _x, _y in ranges)]
    for a, b, first, last in sorted(ranges + singles):
        out.append(text[pos:b])
        if first and (last or first) and not text[b:b + 2] == " (":
            out.append(f" ({_when(first, last, today)})")
        pos = b
    out.append(text[pos:])
    return "".join(out)


def now_block() -> str:
    """TODAY for the system prompt: the date in words, the weekday, the time, and the ranges people ask about."""
    now = bd_now()
    today = now.date()
    week_end = today + timedelta(days=(4 - today.weekday()) % 7 or 7)  # the coming Friday (Bangladesh weekend)
    next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    return (
        "TIME (from the server clock — the only source for 'today'; never guess the date):\n"
        f"- now: {_DAYS[today.weekday()]}, {bangla_date(today)}, {now.strftime('%H:%M')} (Bangladesh time) = {today.isoformat()}\n"
        f"- tomorrow: {(today + timedelta(days=1)).isoformat()} ({_DAYS[(today.weekday() + 1) % 7]})\n"
        f"- this week: {today.isoformat()} to {week_end.isoformat()}; next month starts {next_month.isoformat()}\n"
        "- every date in the data below already says where it stands from today: (আজ), (আগামীকাল), (N দিন পর), "
        "(চলছে) or (শেষ হয়ে গেছে). Trust those notes; never offer a program marked শেষ; say dates to the guest in "
        "Bangla words (e.g. ১৩ নভেম্বর, শুক্রবার)."
    )
