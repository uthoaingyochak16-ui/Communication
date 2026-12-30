"""The AI agent's access control board: which data of this app the agent may READ and which things it may DO.

One JSON setting (app_settings "ai_agent_access"); every switch is checked where the agent would use that data or
do that action (social_ai.respond, agent_tools.propose, social_post_ai). The agent only ever gets PUBLIC data: the
guest / customer database, staff, tasks, reports and "internal" knowledge are not on the board at all — there is no
switch that could open them.

The comment switches are the same ones as Social Inbox → পোস্ট → AI (social_post_ai): one source, two places to see it.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from . import models

KEY = "ai_agent_access"

# key, group, label, what it means, default
ITEMS: list[tuple[str, str, str, str, bool]] = [
    ("qa", "data", "প্রশ্নোত্তর নলেজ", "নলেজ বেসের প্রশ্ন-উত্তর থেকে উত্তর দেওয়া", True),
    ("sheets", "data", "নলেজ শিট (টেবিল)", "নিজেদের বানানো শিট: ফি তালিকা, সময়সূচি ইত্যাদি", True),
    ("variables", "data", "ভেরিয়েবল (প্রায়ই বদলায়)", "আজকের অফার, আসন সংখ্যা, অফিস খোলা কি না", True),
    ("programs", "data", "প্রোগ্রাম তালিকা", "প্রোগ্রাম সেকশনের প্রকাশিত প্রোগ্রাম: নাম, তারিখ, স্থান, ফি, রেজিস্ট্রেশন লিংক", True),
    ("contacts", "data", "যোগাযোগ তালিকা", "শাখা, সেন্টার, সেলের ঠিকানা ও ফোন নম্বর", True),
    ("books", "data", "বইয়ের তালিকা", "বইয়ের নাম, মূল্য ও লিংক", True),
    ("links", "data", "ওয়েবসাইটের লিংক", "quantummethod.org.bd-এর কোন বিষয়ের কোন পাতা", True),
    ("images", "data", "অতিথির পাঠানো ছবি দেখা",
     "অতিথি ছবি পাঠালে (ফর্ম, পেমেন্টের রসিদ, পোস্টার, স্ক্রিনশট) AI মডেলকে ছবিটি দেখিয়ে বুঝে উত্তর দেয় — ছবি AI কোম্পানির সার্ভারে যায়", True),
    ("voice", "data", "অতিথির ভয়েস মেসেজ শোনা",
     "অতিথি ভয়েস মেসেজ পাঠালে AI মডেল শুনে লেখায় রূপ দেয় ও সেই কথার উত্তর দেয় — ভয়েস AI কোম্পানির সার্ভারে যায়; Gemini বা OpenAI কী লাগে (Anthropic শুনতে পারে না)", True),
    ("video", "data", "অতিথির পাঠানো ভিডিও দেখা",
     "অতিথি ভিডিও পাঠালে কয়েকটি ছবি (ফ্রেম) AI মডেল দেখে আর ভিডিওর কথা শুনে বুঝে উত্তর দেয় — ভিডিওর অংশ AI কোম্পানির সার্ভারে যায়; কথা শুনতে Gemini বা OpenAI কী লাগে", True),
    ("files", "data", "অতিথির পাঠানো ফাইল পড়া",
     "অতিথি PDF, Word, Excel, লেখার ফাইল পাঠালে ফাইলের লেখা পড়ে বুঝে উত্তর দেয় — লেখার অংশ AI কোম্পানির সার্ভারে যায়", True),
    ("read_links", "data", "অতিথির পাঠানো লিংক পড়া",
     "অতিথি কোনো ওয়েবসাইটের লিংক পাঠালে পাতাটি খুলে পড়ে বুঝে উত্তর দেয় (শুধু সবার জন্য খোলা পাতা; Facebook / লগইনের পাতা নয়)", True),
    ("topic_docs", "data", "AI-এর টপিক ডকুমেন্ট",
     "যে বিষয়ের উত্তর ডেটাবেসে ছিল না, AI আমাদের তথ্য থেকে তার যে ডকুমেন্ট লিখেছে (AI-কে শেখানো → AI-এর টপিক ডকুমেন্ট) — সেখান থেকে উত্তর দেওয়া", True),
    ("own_records", "data", "অতিথির নিজের রেকর্ড", "যে অতিথি কথা বলছেন শুধু তার নিজের রেজিস্ট্রেশন / অনুরোধের অবস্থা", True),
    ("understand_first", "inbox", "খোঁজার আগে অতিথির চাওয়া বোঝা",
     "খোঁজার আগে AI বুঝে নেয় অতিথি ঠিক কী জানতে চান, তারপর সেই অনুযায়ী (বাংলায়, ডেটার শব্দে) ডেটাবেসে খোঁজে; শেষ যাচাইও "
     "মেলায় উত্তরে ঠিক সেটি আছে কিনা (প্রতি প্রশ্নে একটি ছোট বাড়তি AI কল)", True),
    ("final_check", "inbox", "উত্তর পাঠানোর আগে শেষ যাচাই",
     "অতিথিকে পাঠানোর আগে AI আরেকবার মিলিয়ে দেখে — অতিথি যা চেয়েছেন উত্তরে তা আছে কিনা, তথ্য ঠিক কিনা; ভুল হলে ঠিক করে পাঠায় (প্রতি উত্তরে একটি বাড়তি AI কল)", True),
    ("ask_contact", "inbox", "নাম ও মোবাইল নম্বর চাওয়া", "প্রথম কথোপকথনে পূর্ণ নাম ও নম্বর চাওয়া (প্রোফাইলে থাকলে আর কখনো নয়)", True),
    ("share_buttons", "inbox", "Messenger-এ এক চাপে নম্বর / ইমেইল শেয়ার", "নম্বর চাইলে Messenger-এর নিজের বোতাম দেখায় — অতিথি চাপলে তাঁর Facebook-এ থাকা নম্বর / ইমেইল আসে (অনুমতি চেয়ে)", True),
    ("send_programs", "inbox", "প্রোগ্রামের তালিকা / কার্ড পাঠানো", "অতিথির প্রয়োজন মিললে প্রোগ্রামের তালিকা ও রেজিস্ট্রেশন লিংক পাঠানো", True),
    ("send_links", "inbox", "ওয়েবসাইটের লিংক পাঠানো", "উত্তরের সঙ্গে প্রাসঙ্গিক পাতার লিংক দেওয়া", True),
    ("register", "inbox", "রেজিস্ট্রেশন করে দেওয়া", "অতিথি চাইলে (নিশ্চিত করার পর) প্রোগ্রামে রেজিস্ট্রেশন / বাতিল", True),
    ("requests", "inbox", "অনুরোধ ও অভিযোগ নথিভুক্ত করা", "কল-ব্যাক, অ্যাপয়েন্টমেন্ট, অভিযোগ, মতামত, দানের খোঁজ", True),
    ("auto_block", "inbox", "গালি / অর্থহীন মেসেজে নিজে ব্লক করা",
     "AI আগে ৩ বার শান্তভাবে বোঝায়; তারপরও চললে কথোপকথনটি ব্লক লিস্টে পাঠায় (বন্ধ থাকলে শুধু বোঝাবে, ব্লক করবে না)", True),
    ("update_details", "inbox", "অতিথির তথ্য হালনাগাদ", "অতিথি নিজে বললে তার নাম / নম্বর / জেলা ঠিক করা", True),
]
# comment switches live in social_post_ai (enabled = read; actions.reply / inbox / like / hide / delete; hide_negative)
COMMENT_ITEMS: list[tuple[str, str, str]] = [
    ("comment_read", "কমেন্ট পড়া ও চিহ্নিত করা", "নতুন কমেন্ট পড়ে ভালো / প্রশ্ন / নেতিবাচক / স্প্যাম চিহ্নিত করা (এটি বন্ধ থাকলে নিচের কোনোটিই চলবে না)"),
    ("comment_reply", "কমেন্টে রিপ্লাই দেওয়া", "প্রশ্ন বা মন্তব্যের প্রকাশ্য উত্তর"),
    ("comment_inbox", "দাম জানতে চাইলে ইনবক্সে জানানো", "কমেন্টে কোর্স / প্রোগ্রামের ফি জানতে চাইলে নলেজ / প্রোগ্রাম তালিকার দাম মেসেঞ্জার ইনবক্সে পাঠানো (শুধু Facebook, প্রতি কমেন্টে একবার)"),
    ("comment_like", "ভালো কমেন্টে লাইক দেওয়া", "প্রশংসা / ধন্যবাদের কমেন্টে লাইক (শুধু Facebook)"),
    ("comment_hide", "স্প্যাম / গালাগাল লুকানো", "স্প্যাম, প্রতারণা, অন্য ব্যবসার লিংক, গালাগাল নিজে থেকে লুকানো"),
    ("comment_hide_negative", "নেতিবাচক কমেন্ট লুকানো", "খারাপ / নেতিবাচক মন্তব্যও নিজে থেকে লুকানো (স্টাফ তালিকায় দেখতে পাবেন, ফিরিয়ে আনা যায়)"),
    ("comment_delete", "কমেন্ট মুছে ফেলা", "শুধু স্পষ্টভাবে বেআইনি / বিপজ্জনক কমেন্ট — ফিরিয়ে আনা যায় না"),
]
# shown on the board as "never": there is no way to open these to the agent
NEVER = [
    "অতিথি / গ্রাহকের ডেটাবেস (অন্য মানুষের নাম, ফোন, ঠিকানা)",
    "স্টাফ, ইউজার ও তাদের পারফরম্যান্স",
    "করণীয়, ফলো-আপ, রিপোর্ট",
    "\"ভেতরের (internal)\" চিহ্নিত নলেজ, শিট ও ভেরিয়েবল",
    "API কী, পাসওয়ার্ড, সেটিংস",
]
DEFAULTS = {key: default for key, _group, _label, _hint, default in ITEMS}
TOOL_SWITCH = {"register": "register", "cancel_registration": "register", "update_my_details": "update_details",
               "create_request": "requests"}
SHEET_SWITCH = {"qf_contacts": "contacts", "qf_books": "books", "qf_links": "links", "programs": "programs", "ai_sources": "links",
                "ai_topics": "topic_docs",
                "qf_content": "website_library"}  # removed 14 Dec 2026: no switch any more = never allowed


def load(db: Session) -> dict[str, bool]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    try:
        stored = json.loads(row.value) if row and row.value else {}
    except ValueError:
        stored = {}
    stored = stored if isinstance(stored, dict) else {}
    return {key: bool(stored.get(key, default)) for key, default in DEFAULTS.items()}


def save(db: Session, data: dict[str, Any]) -> dict[str, bool]:
    current = load(db)
    merged = {key: bool(data[key]) if key in data else current[key] for key in DEFAULTS}
    payload = json.dumps(merged)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    if row is None:
        db.add(models.AppSetting(key=KEY, label="AI agent access board", category="ai", is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()
    return merged


def allowed(db: Session, key: str) -> bool:
    return load(db).get(key, False)


def sheet_allowed(access: dict[str, bool], slug: str) -> bool:
    """A knowledge sheet is governed by its own switch (the built-in ones) or by the general "sheets" switch."""
    return access.get(SHEET_SWITCH.get(slug, "sheets"), False)


def comment_switches(db: Session) -> dict[str, bool]:
    from . import social_post_ai

    cfg = social_post_ai.load(db)
    actions = cfg["actions"]
    return {"comment_read": bool(cfg["enabled"]), "comment_reply": bool(actions.get("reply")),
            "comment_like": bool(actions.get("like")), "comment_hide": bool(actions.get("hide")),
            "comment_hide_negative": bool(cfg.get("hide_negative")), "comment_delete": bool(actions.get("delete")),
            "comment_inbox": bool(actions.get("inbox"))}


def save_comment_switches(db: Session, data: dict[str, Any]) -> dict[str, bool]:
    from . import social_post_ai

    cfg = social_post_ai.load(db)
    actions = dict(cfg["actions"])
    for key, action in (("comment_reply", "reply"), ("comment_like", "like"), ("comment_hide", "hide"), ("comment_delete", "delete"),
                           ("comment_inbox", "inbox")):
        if key in data:
            actions[action] = bool(data[key])
    change: dict[str, Any] = {"actions": actions}
    if "comment_read" in data:
        change["enabled"] = bool(data["comment_read"])
    if "comment_hide_negative" in data:
        change["hide_negative"] = bool(data["comment_hide_negative"])
    social_post_ai.save(db, change)
    return comment_switches(db)


def board(db: Session) -> dict[str, Any]:
    access = load(db)
    comments = comment_switches(db)
    return {
        "groups": [
            {"key": "data", "title": "AI কোন ডেটা পড়তে পারবে", "hint": "বন্ধ করলে AI ওই তথ্য থেকে আর উত্তর দেবে না।",
             "items": [{"key": k, "label": label, "hint": hint, "on": access[k]} for k, g, label, hint, _d in ITEMS if g == "data"]},
            {"key": "inbox", "title": "ইনবক্সে AI কী কী করতে পারবে", "hint": "প্রতিটি কাজের আলাদা অনুমতি।",
             "items": [{"key": k, "label": label, "hint": hint, "on": access[k]} for k, g, label, hint, _d in ITEMS if g == "inbox"]},
            {"key": "comments", "title": "পোস্টের কমেন্টে AI কী কী করতে পারবে", "hint": "পড়া, রিপ্লাই, লাইক, লুকানো — প্রতিটির আলাদা অনুমতি।",
             "items": [{"key": k, "label": label, "hint": hint, "on": comments[k]} for k, label, hint in COMMENT_ITEMS]},
        ],
        "never": NEVER,
    }
