"""Social Inbox block list (user, 30 Dec 2026): a guest who keeps abusing us or keeps sending meaningless messages.

The AI first tries to calm / explain (len(CALM) times); only when they go on is the conversation blocked, with why and
when. The judgement is the model's (guest_intent "conduct"); without a model only plain swear words count. Emergency
words never reach this (guest_agent answers them first) and even lift a block. A blocked conversation still stores its
messages, but gets no reply, bell or lead and leaves the inbox list. This is OUR inbox only: nothing is blocked on Meta.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models
from .models import bd_now

logger = logging.getLogger(__name__)

AI = "ai"  # blocked_by when the AI did it, else a user id
FORGET_AFTER = timedelta(days=7)  # an old quarrel does not count today

CALM = {
    "abuse": [
        "আপনি হয়তো কোনো কারণে কষ্ট পেয়েছেন বা বিরক্ত হয়েছেন, সেজন্য দুঃখিত। কী হয়েছে একটু খুলে বলুন, আমরা মন দিয়ে শুনব। 🙏",
        "আপনার রাগটা আমরা বুঝতে চেষ্টা করছি। তবে সুন্দরভাবে বললে আমাদের সাহায্য করা সহজ হয়। কোন বিষয়ে সমস্যা, দয়া করে বলুন।",
        "আমরা সত্যিই আপনাকে সাহায্য করতে চাই। অনুরোধ, এভাবে গালি বা কটু কথা লিখবেন না। এমন চলতে থাকলে এই কথোপকথন বন্ধ করে দিতে হবে।",
    ],
    "nonsense": [
        "আপনার কথাটি ঠিক বুঝতে পারিনি। কী জানতে চান, একটু সহজ করে লিখবেন?",
        "এখনো বুঝতে পারছি না। কোর্স, মেডিটেশন, প্রোগ্রাম বা অন্য কোনো বিষয়ে জানতে চাইলে সেটি লিখুন, আমরা সাহায্য করব।",
        "আমরা সাহায্য করতে চাই, কিন্তু এমন মেসেজের উত্তর দেওয়া যাচ্ছে না। প্রয়োজনের কথাটি লিখুন। এমন চলতে থাকলে এই কথোপকথন বন্ধ করে দিতে হবে।",
    ],
}
WHY = {"abuse": "গালি / অপমানজনক কথা", "nonsense": "উল্টাপাল্টা / অর্থহীন মেসেজ"}

# only when no model judged the message. Vulgar words only: "চোর / প্রতারক / fraud" may be a real complaint, not abuse
_SWEAR = re.compile(
    r"(?<![\wঀ-৿])(?:হারামি|হারামী|হারামজাদ|কুত্তার\s*বাচ্চা|শুয়োরের|শুয়োরের|খানকি|খানকী|মাগি|মাগী|বেশ্যা|চুদ|চোদ|বোকাচোদ|মাদারচোদ|"
    r"harami|haramjad|kuttar\s*bac|shuorer|khanki|chudi|choda|bokacho|madarcho|fuck|motherfuck|bitch|bastard|asshole)", re.I)


def block(contact: models.SocialContact, reason: str, by: str) -> None:
    contact.blocked_at, contact.blocked_by, contact.block_reason = bd_now(), by, reason
    contact.bot_state = {k: v for k, v in (contact.bot_state or {}).items() if k not in ("conduct", "pending_reply")}


def unblock(contact: models.SocialContact) -> None:
    contact.blocked_at = contact.blocked_by = contact.block_reason = None


def silent(db: Session, contact: models.SocialContact, text: str) -> bool:
    """Blocked: no reply, bell or lead. A blocked person who writes emergency words is let back in at once."""
    if contact.blocked_at is None:
        return False
    from . import social_ai

    if social_ai.emergency_hit(social_ai.load_config(db), text):
        logger.warning("contact %s unblocked: emergency words", contact.id)
        unblock(contact)
        return False
    return True


def judge(contact: models.SocialContact, text: str, intent: Optional[dict[str, Any]], may_block: bool) -> Optional[str]:
    """The calm reply, "" when the conversation was blocked now, None = an ordinary message (answer it)."""
    kind = intent.get("conduct") if intent else ("abuse" if _SWEAR.search(text or "") else None)
    state = dict(contact.bot_state or {})
    past = state.get("conduct") or {}
    count = int(past.get("count") or 0)
    if count and bd_now() - datetime.fromisoformat(past["at"]) > FORGET_AFTER:
        count = 0
    if kind not in CALM:
        if intent and past:  # an ordinary message: one strike less
            state["conduct"] = {**past, "count": count - 1}
            if count <= 1:
                state.pop("conduct")
            contact.bot_state = state
        return None
    steps = CALM[kind]
    if count >= len(steps) and may_block and not (contact.external_id or "").startswith("aitest-"):
        words = re.sub(r"\s+", " ", text or "").strip()[:200]
        block(contact, f"AI {'০১২৩৪৫'[len(steps)]} বার বোঝানোর পরও {WHY[kind]} চলেছে। শেষ মেসেজ: “{words}”", AI)
        logger.info("contact %s blocked by the AI (%s)", contact.id, kind)
        return ""
    contact.bot_state = {**state, "conduct": {"count": min(count + 1, len(steps)), "at": bd_now().isoformat()}}
    return steps[min(count, len(steps) - 1)]
