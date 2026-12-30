"""Social Inbox → পেজ টুলস → কমেন্ট ফিল্টার: hide (or delete) a new post comment that contains a word from the
team's own list — like Meta's "hide comments containing these words". Works without any AI model and whether or not
the AI comment agent is on; it runs first, so a filtered comment never reaches the agent or staff's "new" list.

Words: the admin's list, plus (switch) the built-in abuse words of the comment agent and (switch) spam / link words.
Matching ignores case; an English / Banglish word must match as a whole word ("ass" never hides "class"); a Bangla
word matches inside a longer word too (its endings: "বাজে" also hides "বাজেভাবে").

Hidden comments stay visible to their author and friends (Meta's rule) and can be shown again from the কমেন্ট tab.
Setting: AppSetting `social_comment_filter`. Edit: social.manage; see: social.comments.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models, social_bot, social_comments

logger = logging.getLogger(__name__)

KEY = "social_comment_filter"
DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "words": [],  # the team's own words / phrases
    "abuse": True,  # also the built-in abuse words (social_post_ai._ABUSE)
    "spam": False,  # also spam / link words (social_post_ai._SPAM)
    "action": "hide",  # hide | delete
    "channels": [],  # [] = every connected Page / Instagram account
}
MAX_WORDS = 300


def load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    stored: dict[str, Any] = {}
    if row and row.value:
        try:
            stored = json.loads(row.value) or {}
        except ValueError:
            stored = {}
    cfg = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    cfg["enabled"], cfg["abuse"], cfg["spam"] = bool(cfg["enabled"]), bool(cfg["abuse"]), bool(cfg["spam"])
    cfg["action"] = "delete" if cfg.get("action") == "delete" else "hide"
    cfg["words"] = clean_words(cfg.get("words"))
    cfg["channels"] = [str(c) for c in (cfg.get("channels") or [])][:100]
    return cfg


def clean_words(words: Any) -> list[str]:
    if isinstance(words, str):
        words = re.split(r"[\n,]+", words)
    out: list[str] = []
    for w in words if isinstance(words, list) else []:
        w = " ".join(str(w or "").split())[:80]
        if w and w.lower() not in {x.lower() for x in out}:
            out.append(w)
    return out[:MAX_WORDS]


def save(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    merged = {**load(db), **{k: v for k, v in (data or {}).items() if k in DEFAULTS}}
    merged["words"] = clean_words(merged.get("words"))
    payload = json.dumps(merged, ensure_ascii=False)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    if row is None:
        db.add(models.AppSetting(key=KEY, label="Social comment keyword filter", category="social", is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()
    return load(db)


def _norm(text: str) -> str:
    from . import social_ai

    return social_ai._nukta((text or "").lower())


_BN = re.compile(r"[ঀ-৿]")


def _hits(text: str, word: str) -> bool:
    w = _norm(word).strip()
    if not w:
        return False
    if _BN.search(w):
        return w in text
    return re.search(r"(?<![a-z0-9ঀ-৿])" + re.escape(w) + r"(?![a-z0-9])", text) is not None


def matched_word(cfg: dict[str, Any], message: str) -> Optional[str]:
    """The first filter word the comment contains (None = it passes)."""
    from . import social_post_ai

    text = _norm(message)
    if not text:
        return None
    words = list(cfg["words"])
    if cfg["abuse"]:
        words += list(social_post_ai._ABUSE)
    if cfg["spam"]:
        words += list(social_post_ai._SPAM)
    return next((w for w in words if _hits(text, w)), None)


async def apply(db: Session, channel: dict, row: models.SocialPostComment) -> Optional[str]:
    """Check one newly stored comment; hide / delete it on the platform when it matches. Returns the action done."""
    cfg = load(db)
    if not cfg["enabled"] or row.status != "new" or (cfg["channels"] and row.channel_id not in cfg["channels"]):
        return None
    word = matched_word(cfg, row.message or "")
    if word is None:
        return None
    from . import social_posts

    demo = str(row.comment_id).startswith("demo-")
    action = cfg["action"]
    try:
        if not demo:
            if action == "delete":
                await social_comments.delete(channel, row)
            else:
                await social_comments.set_hidden(channel, row, True)
    except social_bot.SocialSendError as exc:
        row.error = f"কমেন্ট ফিল্টার: {exc}"[:500]
        db.commit()
        logger.info("comment filter could not %s %s: %s", action, row.comment_id, exc)
        return None
    row.status = "deleted" if action == "delete" else "hidden"
    row.ai_checked_at = row.ai_checked_at or models.bd_now()  # the AI comment agent leaves it alone
    note = f"কমেন্ট ফিল্টার: “{word}” শব্দ — {'মোছা' if action == 'delete' else 'লুকানো'}"
    social_posts.log_reply(db, row.post_id, None, row.comment_id, "ai_action", note, None, source="filter")
    db.commit()
    return action
