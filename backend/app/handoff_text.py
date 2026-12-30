"""Why a conversation needs a staff member — in plain Bangla for the inbox ("স্টাফ দরকার" badge and its pop-up card).

The reasons are stored as short English notes (logs, older data); `label()` turns them, and the request kinds the AI
records (callback, appointment …), into one line staff understand at a glance.
"""
from __future__ import annotations

import re
from typing import Any

KINDS = {
    "complaint": ("অভিযোগ", "ti-alert-triangle"),
    "callback": ("কল-ব্যাক চেয়েছেন", "ti-phone-call"),
    "appointment": ("অ্যাপয়েন্টমেন্ট চেয়েছেন", "ti-calendar-event"),
    "service": ("সেবার অনুরোধ", "ti-heart-handshake"),
    "donation_inquiry": ("অনুদান বিষয়ে জানতে চান", "ti-coin"),
    "notify": ("প্রোগ্রাম এলে জানাতে বলেছেন", "ti-bell-ringing"),
    "follow_up": ("ফলো-আপ দরকার", "ti-repeat"),
    "emergency": ("জরুরি", "ti-urgent"),
    "unanswered": ("AI উত্তর দিতে পারেনি", "ti-help-circle"),
    "restricted": ("সংবেদনশীল বিষয়", "ti-shield-exclamation"),
    "check": ("মিলিয়ে দেখা দরকার", "ti-list-check"),
}

INTENTS_BN = {"complaint": "অভিযোগ", "criticism": "সমালোচনা", "health": "স্বাস্থ্য বিষয়ক প্রশ্ন"}

# (pattern in the stored English note, kind, Bangla line)
_RULES: list[tuple[str, str, str]] = [
    (r"emergency|self-harm", "emergency", "অতিথির মেসেজে জরুরি / আত্মক্ষতির কথা আছে — এখনই একজন কথা বলুন"),
    (r"restricted topic", "restricted", "নিষিদ্ধ / সংবেদনশীল বিষয়ে প্রশ্ন — AI উত্তর দেয়নি, স্টাফ উত্তর দিন"),
    (r"broke a restriction", "restricted", "AI নিয়ম মেনে উত্তর লিখতে পারেনি — স্টাফ উত্তর দিন"),
    (r"internal-only data", "check", "AI-এর খসড়ায় ভেতরের তথ্য ছিল, পাঠানো হয়নি — স্টাফ নিশ্চিত করে উত্তর দিন"),
    (r"value that is not confirmed", "check", "উত্তরের একটি তথ্য (ভেরিয়েবল) নিশ্চিত নয় — মিলিয়ে উত্তর দিন"),
    (r"belongs to another profile", "check", "অতিথি অন্য প্রোফাইলের নম্বর দিয়েছেন — একই মানুষ কিনা মিলিয়ে দেখুন"),
    (r"model unavailable", "unanswered", "AI মডেল এখন কাজ করছে না — স্টাফ উত্তর দিন"),
    (r"could not answer", "unanswered", "AI নলেজে নিশ্চিত উত্তর পায়নি — স্টাফ উত্তর দিন"),
    (r"human follow-up", "follow_up", "AI মনে করছে এই অতিথির সাথে একজন মানুষের কথা বলা দরকার"),
    (r"^complaint", "complaint", "অতিথি অভিযোগ করেছেন"),
]


def classify(reason: str) -> tuple[str, str]:
    """(kind, Bangla line) for a stored English reason."""
    text = reason or ""
    for pattern, kind, line in _RULES:
        if re.search(pattern, text, re.IGNORECASE):
            if kind == "follow_up":
                m = re.search(r"\((\w+)", text)
                what = INTENTS_BN.get(m.group(1)) if m else None
                if what:
                    line = f"অতিথির {what} — একজন মানুষের ফলো-আপ দরকার"
            return kind, line
    return "", text


def _item_from_flat(state: dict[str, Any]) -> dict[str, Any]:
    """An older single mark (before the list existed) as one list item."""
    kind = str(state.get("handoff_kind") or "")
    line = str(state.get("handoff_text") or "")
    if not kind or not line:
        guessed_kind, guessed_line = classify(str(state.get("handoff_reason") or ""))
        kind, line = kind or guessed_kind, line or guessed_line
    return {"id": "0", "kind": kind or "other", "text": line or "AI একজন স্টাফকে ডেকেছে",
            "ref": str(state.get("handoff_ref") or ""), "details": state.get("handoff_details") or {},
            "priority": str(state.get("handoff_priority") or ""), "by": str(state.get("handoff_by") or ""),
            "at": str(state.get("handoff_at") or ""), "note": str(state.get("handoff_reason") or "")}


def _shown(item: dict[str, Any]) -> dict[str, Any]:
    title, icon = KINDS.get(item.get("kind") or "", ("স্টাফ দরকার", "ti-user-exclamation"))
    return {**item, "title": title, "icon": icon}


def describe(state: dict[str, Any]) -> dict[str, Any]:
    """Everything the inbox shows about what a person must do here (empty when nothing): the newest reason on
    top-level keys (badge), and `items` = every open reason, newest first (the pop-up card's list)."""
    if not state.get("needs_agent"):
        return {}
    items = [i for i in (state.get("handoff_items") or []) if isinstance(i, dict)] or [_item_from_flat(state)]
    # newest first; the list is kept in the order the reasons came, which breaks ties within one second
    order = sorted(enumerate(items), key=lambda p: (str(p[1].get("at") or ""), p[0]), reverse=True)
    items = [_shown(i) for _n, i in order]
    return {**items[0], "items": items, "count": len(items)}


def mark(contact: Any, *, kind: str, text: str, reason: str = "", ref: str = "", details: dict[str, Any] | None = None,
         priority: str = "", by: str = "ai") -> None:
    """Add a reason to the conversation's "স্টাফ দরকার" list (the same reason twice is kept once)."""
    import uuid

    from .models import bd_now

    state = dict(contact.bot_state or {})
    items = [i for i in (state.get("handoff_items") or []) if isinstance(i, dict)]
    if not items and state.get("needs_agent"):
        items = [_item_from_flat(state)]  # keep a reason marked before the list existed
    item = {"id": uuid.uuid4().hex[:8], "kind": kind, "text": text[:300], "note": (reason or text)[:300], "ref": ref,
            "details": {k: v for k, v in (details or {}).items() if v not in (None, "", [])}, "priority": priority,
            "by": by, "at": bd_now().isoformat(timespec="seconds")}
    items = [i for i in items if not (i.get("kind") == kind and i.get("ref") == ref and i.get("text") == item["text"])]
    items = (items + [item])[-12:]
    state.update({
        "needs_agent": True, "handoff_items": items, "handoff_kind": kind, "handoff_text": item["text"],
        "handoff_reason": item["note"], "handoff_ref": ref, "handoff_details": item["details"], "handoff_by": by,
        "handoff_at": item["at"],
    })
    if priority:
        state["handoff_priority"] = priority
    contact.bot_state = state


def done(state: dict[str, Any], item_id: str) -> dict[str, Any]:
    """One reason dealt with; the conversation leaves the list when none is left."""
    items = [i for i in (state.get("handoff_items") or []) if isinstance(i, dict) and str(i.get("id")) != str(item_id)]
    if item_id == "0" or not items:
        return {k: v for k, v in state.items() if k not in CLEAR_KEYS}
    latest = max(enumerate(items), key=lambda p: (str(p[1].get("at") or ""), p[0]))[1]
    return {**state, "handoff_items": items, "handoff_kind": latest.get("kind"), "handoff_text": latest.get("text"),
            "handoff_reason": latest.get("note"), "handoff_ref": latest.get("ref"),
            "handoff_details": latest.get("details") or {}, "handoff_by": latest.get("by"), "handoff_at": latest.get("at")}


CLEAR_KEYS = ("needs_agent", "handoff_reason", "handoff_by", "handoff_at", "handoff_priority", "handoff_kind",
              "handoff_text", "handoff_ref", "handoff_details", "handoff_items")
