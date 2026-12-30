"""Understand the guest FIRST, then search (user's rule, 12 Dec 2026).

"kono kisu khojar age valo kore guest er request bujhar try koro, guest exact ki chacche, then sei onujayi database e
search korbe; ja khuje pabe ta guest er request er sathe milabe, confirm korbe, then final kore send korbe."

One small, separate model call before round 0's search: what the guest wants to know (one line) and 1–3 search
phrases in plain Bangla (Banglish written in Bangla, the guest's words AND the words our data would use). The agent then
searches with the guest's own words AND each phrase, the "wants" line goes into the agent's prompt and into the final
check (reply_review), which confirms the draft answers exactly that. No model / error / bad JSON → None: the old
search with the guest's words still runs, nothing is blocked.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

SYSTEM = "You read a guest's message before a knowledge-base search. Reply with JSON only."
TIMEOUT = 12
RETRY_TIMEOUT = 8
MAX_QUERIES = 5  # up to 3 Bangla + 2 English: our data is in both (English Q&A, contact rows, book list)

PROMPT = """Our organisation: Quantum Foundation / Quantum Method (Bangladesh) — meditation courses, programs, events,
centres / offices, books, donations (sadakayon), blood donation, Shuddhachar Olympiad, services.
Guests write Bangla, Banglish (Bangla in Latin letters) or English, often with spelling mistakes.

EARLIER IN THIS CHAT:
{history}

GUEST'S NEW MESSAGE: {text}

Work out EXACTLY what the guest wants to know or do (read the earlier chat when the message is short or says
"eta / egulo / sekhane"). Then write search phrases for our knowledge base, which holds data in BOTH Bangla and
English: 1-3 plain Bangla phrases in the words our data would use (Banglish → Bangla script, e.g. "rokto dite chai" →
"রক্তদান", "chhatro" → "শিক্ষার্থী", "vorti" → "ভর্তি রেজিস্ট্রেশন") AND 1-2 English phrases ("blood donation",
"head office address"); the subject first, no filler words. Do NOT answer the guest.
"conduct" judges the NEW message only: "abuse" = swearing, insults, threats or sexual talk aimed at us with nothing to
answer in it; "nonsense" = random letters, trolling or pointless talk that clearly wants nothing. Everything else is
"ok", and when in doubt "ok": a complaint or criticism (even angry or rude), sadness, illness, wanting to die, a joke,
an off-topic question, spelling mistakes, another language, a short or unclear message, an answer to our question.

Reply ONLY JSON:
{{"wants": "<one short line in English: what exactly they want to know / do>",
 "kind": "question" | "request" | "info_given" | "greeting" | "thanks" | "other",
 "conduct": "ok" | "abuse" | "nonsense",
 "queries": ["<1 to 3 short Bangla search phrases, best first>", "<1 or 2 short English search phrases>"]}}"""


# only when the team added tools (agent/custom_tools.py): chosen here, by meaning — the answering model never called one
# by itself, it said "we do not have that" (real-model run, 28 Dec 2026)
TOOLS = """

The team also gave us these outside tools (name: when to use):
{tools}
When the message fits one's "when", add to the JSON "tool": {{"name": "<its name>", "query": "<only the search words it
needs, never a name, phone or e-mail>"}}. When none fits: "tool": null."""


# what the team taught, picked here by meaning: the word match missed other wordings, and the answering model passed over
# a taught lesson that was only listed in its prompt (real-model run, 30 Dec 2026)
TAUGHT = """

Our team taught what to do in these situations (id: when):
{whens}
Add to the JSON "taught": [ids, best first, at most 2] of the ones the guest's NEW message really is a case of — by
MEANING, also in other words ("my mother has cancer" is a case of "a guest tells of an illness"). Only a shared word or
topic is not enough. None: []."""


def _clean(items: Any, text: str) -> list[str]:
    out: list[str] = []
    for q in items if isinstance(items, list) else []:
        q = re.sub(r"\s+", " ", str(q or "")).strip()[:120]
        if len(q) >= 2 and q.lower() != (text or "").strip().lower() and q not in out:
            out.append(q)
    return out[:MAX_QUERIES]


def parse(raw: str, text: str) -> Optional[dict[str, Any]]:
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    wants = re.sub(r"\s+", " ", str(data.get("wants") or "")).strip()[:240]
    queries = _clean(data.get("queries"), text)
    conduct = str(data.get("conduct") or "ok")
    if not wants and not queries and conduct == "ok":
        return None
    tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
    taught = data.get("taught") if isinstance(data.get("taught"), list) else []
    return {"wants": wants, "taught_ids": taught, "kind": str(data.get("kind") or "other")[:20], "queries": queries, "conduct": conduct,
            **({"tool": {"name": str(tool["name"])[:40], "query": str(tool.get("query") or "")[:150]}} if tool.get("name") else {})}


async def understand(db: Session, cfg: dict[str, Any], text: str, history: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """{"wants", "kind", "queries"} or None (no model / error: the plain search still runs)."""
    from . import social_ai

    earlier = "\n".join(f"- {'guest' if h.get('role') == 'user' else 'us'}: {str(h.get('text') or '')[:250]}"
                        for h in (history or [])[-6:]) or "-"
    message = PROMPT.format(history=earlier, text=(text or "")[:800])
    from .agent import custom_tools

    tools = custom_tools.active(db, False)
    if tools:
        message += TOOLS.format(tools="\n".join(f"- {t['name']}: {t['when']}" for t in tools))
    from . import ai_learning

    whens = ai_learning.whens(db)
    if whens:
        message += TAUGHT.format(whens="\n".join(
            f"- {w['id']}: {' '.join((w['title'] + ' — ' if w['title'] else '').split() + w['situation'].split())[:260]}" for w in whens))
    # one more try: without the phrases a Banglish question misses what the team taught in Bangla (28 Dec 2026)
    for timeout in (TIMEOUT, RETRY_TIMEOUT):
        try:
            raw = await social_ai._llm(db, SYSTEM, message, [], {**cfg, "timeout_seconds": timeout}, max_tokens=600,
                                       json_mode=True)
            got = parse(raw, text)
            if got:
                ids = [str(i) for i in got.pop("taught_ids", [])]
                got["taught"] = [w for i in ids for w in whens if str(w["id"]) == i][:2]
            if got or (raw or "").rstrip().endswith(("}", "`")):
                return got
            logger.warning("guest intent failed: the answer was cut")
        except Exception as exc:  # noqa: BLE001 - understanding never blocks a reply
            logger.warning("guest intent failed: %s", type(exc).__name__)
    return None
