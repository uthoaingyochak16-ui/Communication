"""Central role/permission logic.

Everything that decides "can this user do X" goes through this module:

    get_effective_permissions(db, user)          -> set[str]   (global, drives the UI)
    has_group_perm(db, user, group_id, perm)     -> bool       (per-group actions)
    require_perm("chat.use")                     -> FastAPI dependency
    visible_group_ids(db, user)                  -> set[str] | None   (None = every group)

Permissions are plain strings listed in PERMISSIONS. A Role is just a named set
of those strings stored in the database, so the Super Admin can edit them at
runtime from the Roles page.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import Depends, HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from . import models, schemas
from .auth import get_current_user
from .database import get_db
from .models import bd_now

# ── Permission catalog ────────────────────────────────────────────────────
# (key, label, category)
PERMISSIONS: list[tuple[str, str, str]] = [
    # ── Pages in the side menu ──
    ("settings.view", "সেটিংস", "বিভাগ (মেনুর পেজ)"),
    ("groups.view", "গ্রুপ (গ্রুপ দেখা ও যোগদানের অনুরোধ পাঠানো)", "বিভাগ (মেনুর পেজ)"),
    ("ai_widget.use", "AI চ্যাট উইজেট", "AI এজেন্ট ও AI চ্যাট"),
    ("user_list.view", "ইউজার প্রোফাইল", "বিভাগ (মেনুর পেজ)"),
    ("chat.use", "চ্যাট", "বিভাগ (মেনুর পেজ)"),
    ("ai_analysis.use", "AI ডেটা বিশ্লেষণ — AI চ্যাটে চার্ট, ট্রেন্ড, পূর্বাভাস", "AI এজেন্ট ও AI চ্যাট"),
    # ── AI chat agent: what the AI may do FOR this role (user, 20 Dec 2026: "role wise ai agent ki ki access pabe ar
    #    ki ki pabe na"). Always inside the person's own permissions; a person may get / lose one on top (AI_USER_ACCESS).
    ("ai_chat.read_data", "AI চ্যাট: অ্যাপের ডেটা পড়ে উত্তর (অতিথি, করণীয়, রিপোর্ট, ইনবক্স … — নিজের অনুমতির মধ্যে)", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.change_data", "AI চ্যাট: কার্ড দিয়ে যোগ / এডিট / আপডেট (নিশ্চিত করলে তবেই)", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.send", "AI চ্যাট: অতিথি / সহকর্মীকে মেসেজ পাঠানোর কার্ড", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.fill_form", "AI চ্যাট: খোলা পাতার ফর্মে লিখে দেওয়া (পাঠানো / সেভ নিজে চাপতে হয়)", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.teach", "AI চ্যাট: AI-কে শেখানো (নলেজ, নিয়ম, ওয়ার্কফ্লো, AI বিভাগের সেটিং)", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.hermes", "AI চ্যাট: Hermes কমান্ড ও Hermes-এর কাজ", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.web", "AI চ্যাট: ওয়েব সার্চ ও বাইরের পেজ পড়া", "AI এজেন্ট ও AI চ্যাট"),
    ("ai_chat.files", "AI চ্যাট: ফাইল / ছবি / অডিও দেওয়া", "AI এজেন্ট ও AI চ্যাট"),
    ("social.view", "ইনবক্স ও লিড (Messenger / WhatsApp)", "বিভাগ (মেনুর পেজ)"),
    ("dashboard.view", "ওভারভিউ", "বিভাগ (মেনুর পেজ)"),
    ("events.view", "প্রোগ্রাম", "বিভাগ (মেনুর পেজ)"),
    ("guests.view", "অতিথির প্রোফাইল", "বিভাগ (মেনুর পেজ)"),
    ("tasks.view", "করণীয় (নিজের; “সবার করণীয় দেখা” থাকলে সবার)", "বিভাগ (মেনুর পেজ)"),
    ("followups.view", "ফলোআপ (নিজের; “সবার করণীয় দেখা” থাকলে সবার)", "বিভাগ (মেনুর পেজ)"),
    ("reports.view", "রিপোর্ট", "বিভাগ (মেনুর পেজ)"),
    ("sheets.view", "শিট", "বিভাগ (মেনুর পেজ)"),
    ("performance.view", "টিমের পারফরম্যান্স — সব বাণীবাহক, লক্ষ্য, পয়েন্ট, মতামত", "বিভাগ (মেনুর পেজ)"),
    ("performance.own", "আমার পারফরম্যান্স", "বিভাগ (মেনুর পেজ)"),
    ("insights.view", "বিশ্লেষণ — ফানেল, উৎস, লিড স্কোর, টিম, পূর্বাভাস, এলাকা, সেগমেন্ট, মতামত (নিজের অনুমতিসীমার ডেটা)", "বিভাগ (মেনুর পেজ)"),
    # ── Tasks & follow-ups ──
    ("tasks.view_all", "সবার করণীয় ও ফলোআপ দেখা (না থাকলে শুধু নিজের)", "করণীয় ও ফলোআপ"),
    ("tasks.manual_entry", "হাতে লিড এন্ট্রি ও Imported Sheet-এর লিড পাঠানো", "করণীয় ও ফলোআপ"),
    ("tasks.assign", "বাণীবাহকদের করণীয় এসাইন (একসাথে এসাইন)", "করণীয় ও ফলোআপ"),
    ("tasks.mark_important", "করণীয় “Most Important” চিহ্নিত করা", "করণীয় ও ফলোআপ"),
    ("tasks.delete", "যেকোনো করণীয় মোছা (একসাথে মোছা)", "করণীয় ও ফলোআপ"),
    ("tasks.delete_own", "নিজের তৈরি করণীয় মোছা", "করণীয় ও ফলোআপ"),
    ("tasks.bypass_limits", "দৈনিক ফলোআপ সীমা প্রযোজ্য নয়", "করণীয় ও ফলোআপ"),
    ("users.set_limits", "বাণীবাহকদের দৈনিক করণীয় / ফলোআপ সীমা নির্ধারণ", "করণীয় ও ফলোআপ"),
    ("stages.manage", "অতিথির স্টেজ তালিকা সম্পাদনা", "করণীয় ও ফলোআপ"),
    ("calls.make", "অতিথিকে সরাসরি কল (সফটফোন)", "করণীয় ও ফলোআপ"),
    ("calls.view_numbers", "কার SIP নম্বর কোনটি — তালিকা দেখা", "করণীয় ও ফলোআপ"),
    ("calls.recordings", "কলের ইতিহাস ও কল রেকর্ড দেখা / শোনা", "করণীয় ও ফলোআপ"),
    # ── Guests ──
    ("guests.view_all", "সব অতিথির প্রোফাইল দেখা (না থাকলে শুধু নিজের এসাইন করা অতিথি)", "অতিথি"),
    ("guests.manage", "অতিথির প্রোফাইল তৈরি / সম্পাদনা", "অতিথি"),
    ("guests.programs_edit", "অতিথির প্রোফাইলে প্রোগ্রাম / তারিখ যোগ ও মোছা", "অতিথি"),
    ("guests.attendance", "অতিথির প্রোগ্রামে উপস্থিত / অনুপস্থিত নির্ধারণ", "অতিথি"),
    ("guests.delete", "অতিথির প্রোফাইল মোছা", "অতিথি"),
    # ── Programs & sheets ──
    ("events.create", "প্রোগ্রাম তৈরি", "প্রোগ্রাম ও শিট"),
    ("events.edit", "প্রোগ্রামের তথ্য ও ফর্মের ঘর সম্পাদনা", "প্রোগ্রাম ও শিট"),
    ("events.publish", "প্রোগ্রাম প্রকাশ / প্রকাশ বন্ধ", "প্রোগ্রাম ও শিট"),
    ("events.view_unpublished", "অপ্রকাশিত ও শেষ হওয়া প্রোগ্রাম দেখা", "প্রোগ্রাম ও শিট"),
    ("events.lead_links", "বিজ্ঞাপনের লিংক শেয়ার (প্রতিটি ফর্ম = নতুন লিড)", "প্রোগ্রাম ও শিট"),
    ("events.registrations", "প্রোগ্রামের রেজিস্ট্রেশন দেখা", "প্রোগ্রাম ও শিট"),
    ("events.registrations_edit", "প্রোগ্রামের রেজিস্ট্রেশন তালিকা সম্পাদনা", "প্রোগ্রাম ও শিট"),
    ("events.delete", "প্রোগ্রাম মোছা", "প্রোগ্রাম ও শিট"),
    ("sheets.edit", "শিট ইমপোর্ট, সিঙ্ক, মোছা ও লিড পাঠানো", "প্রোগ্রাম ও শিট"),
    # ── Reports & performance ──
    ("reports.feedback", "গ্রুপের রিপোর্ট দেখা ও মতামত দেওয়া", "রিপোর্ট ও পারফরম্যান্স"),
    ("reports.manage_fields", "দৈনিক রিপোর্ট ফর্মের ঘর যোগ / সম্পাদনা", "রিপোর্ট ও পারফরম্যান্স"),
    ("performance.manage", "পয়েন্টের নিয়ম, লক্ষ্য ও মতামত নির্ধারণ", "রিপোর্ট ও পারফরম্যান্স"),
    # ── Download / export ──
    ("guests.export", "অতিথির তালিকা CSV / PDF ডাউনলোড", "ডাউনলোড / এক্সপোর্ট"),
    ("followups.export", "ফলোআপ তালিকা CSV / PDF ডাউনলোড", "ডাউনলোড / এক্সপোর্ট"),
    ("events.registrations_export", "প্রোগ্রামের রেজিস্ট্রেশন CSV / PDF ডাউনলোড", "ডাউনলোড / এক্সপোর্ট"),
    ("sheets.export", "শিট CSV / PDF হিসেবে ডাউনলোড", "ডাউনলোড / এক্সপোর্ট"),
    ("social.export", "সোশ্যাল লিড CSV ডাউনলোড", "ডাউনলোড / এক্সপোর্ট"),
    # ── Social, notices, AI ──
    ("social.manage", "সোশ্যাল অটোমেশন ও লিড মোছা", "সোশ্যাল, নোটিশ ও AI"),
    ("social.setup", "ইনবক্সের Page ও নম্বর সংযোগ পরিচালনা", "সোশ্যাল, নোটিশ ও AI"),
    ("ai.access", "AI এজেন্ট বিভাগে প্রবেশ", "AI এজেন্ট ও AI চ্যাট"),
    ("ai.setup", "AI মডেল, API কী ও AI চ্যাট অ্যাক্সেস পরিচালনা", "AI এজেন্ট ও AI চ্যাট"),
    ("ai.access_board", "AI এজেন্টের অ্যাক্সেস কন্ট্রোল বোর্ড — AI কোন ডেটা দেখবে ও কোন কাজ করবে তা ঠিক করা", "AI এজেন্ট ও AI চ্যাট"),
    # ── Social Inbox: who may do what (see SOCIAL_PERMISSIONS) ──
    ("social.view_all", "ইনবক্স: নিজের গ্রুপের সব অতিথির কথোপকথন ও লিড দেখা (না থাকলে কথোপকথন: নিজের ও এসাইন-না-করা; লিড: শুধু নিজের এসাইন করা)", "ইনবক্স"),
    ("social.reply", "ইনবক্স: অতিথিকে রিপ্লাই, ফাইল, রিঅ্যাকশন ও ফরোয়ার্ড পাঠানো", "ইনবক্স"),
    ("social.pin", "ইনবক্স: মেসেজ ও কথোপকথন পিন করা (সবার জন্য)", "ইনবক্স"),
    ("social.comments", "ইনবক্স: পোস্টের কমেন্ট দেখা ও উত্তর দেওয়া", "ইনবক্স"),
    ("social.leads", "ইনবক্স: অতিথি লিড ট্যাব ও লিড এন্ট্রি", "ইনবক্স"),
    ("social.assign", "ইনবক্স: অতিথিকে বাণীবাহক / স্টাফের কাছে এসাইন করা", "ইনবক্স"),
    ("hermes.send_external", "Hermes: নিজের গ্রুপ ও গ্লোবাল অতিথিকে Messenger / WhatsApp / ইমেইল / জানানোর তালিকার মেসেজ পাঠানো", "AI এজেন্ট ও AI চ্যাট"),
    ("social.export_chats", "ইনবক্স: একজন অতিথির চ্যাট ডাউনলোড", "ইনবক্স"),
    ("social.export_all", "ইনবক্স: Page-এর / সব Page-এর সব অতিথির চ্যাট একসাথে ডাউনলোড ও আগের ইতিহাস আনা", "ইনবক্স"),
    ("social.notify", "ইনবক্স: এসাইন-না-করা অতিথির নতুন মেসেজ ও পোস্ট কমেন্টের নোটিফিকেশন", "ইনবক্স"),
    ("knowledge.view", "AI নলেজ: দেখা (প্রশ্নোত্তর, ভেরিয়েবল, অডিট লগ, AI পরীক্ষা)", "AI এজেন্ট ও AI চ্যাট"),
    ("knowledge.edit", "AI নলেজ: যোগ / সম্পাদনা / মোছা / ইমপোর্ট (স্থির তথ্য অনুমোদনের পর চালু)", "AI এজেন্ট ও AI চ্যাট"),
    ("knowledge.approve", "AI নলেজ: স্থির তথ্যের পরিবর্তন অনুমোদন ও রোলব্যাক", "AI এজেন্ট ও AI চ্যাট"),
    ("knowledge.admin", "AI নলেজ: সব কিছু — মুছে ফেলা ফিরিয়ে আনা, ইমপোর্ট নিশ্চিত, ভেরিয়েবল কী বদল", "AI এজেন্ট ও AI চ্যাট"),
    ("chat.broadcast", "নোটিশ বোর্ডে পোস্ট — নোটিশ বোর্ড পেজ সরানো হয়েছে, এখন কোনো কাজে লাগে না", "সোশ্যাল, নোটিশ ও AI"),
    ("banners.manage", "সামনের পাতার ব্যানার তৈরি ও পরিচালনা", "সোশ্যাল, নোটিশ ও AI"),
    ("workflows.run", "AI এজেন্ট: কাজ চালানো (অতিথিদের ইমেইল, রিমাইন্ডার)", "AI এজেন্ট ও AI চ্যাট"),
    ("agent_actions.review", "AI এজেন্ট: এজেন্টের কাজ অনুমোদন / বাতিল", "AI এজেন্ট ও AI চ্যাট"),
    ("workflows.manage", "AI এজেন্ট: ওয়ার্কফ্লো টেমপ্লেট পরিচালনা", "AI এজেন্ট ও AI চ্যাট"),
    ("claude.connect", "Claude AI সংযোগ — Claude Desktop দিয়ে নিজের অ্যাকাউন্টের কাজ (নিজের অনুমতির মধ্যে)", "AI এজেন্ট ও AI চ্যাট"),
    # ── Users ──
    ("users.create", "নতুন ইউজার অ্যাকাউন্ট তৈরি", "ইউজার"),
    ("users.view_contacts", "ইউজার প্রোফাইলে ইমেইল ও মোবাইল দেখা", "ইউজার"),
    ("user_fields.manage", "প্রোফাইলের বাড়তি ঘর যোগ / সম্পাদনা", "ইউজার"),
    # ── Group administration (evaluated per group) ──
    ("group.manage_members", "সদস্য যোগ / বাদ ও রোল দেওয়া", "গ্রুপ এডমিন"),
    ("group.approve_requests", "যোগদানের অনুরোধ অনুমোদন বা বাতিল", "গ্রুপ এডমিন"),
    # ── System-wide (only a Super Admin can hand a role these) ──
    ("settings.manage", "সিস্টেম সেটিংস — ইমেইল (SMTP), পেমেন্ট গেটওয়ে, AI সেটআপ, Google Sheets সংযোগ", "সিস্টেম"),
    ("calls.manage_providers", "সরাসরি কল (SIP) ট্রাঙ্ক সেটআপ — সার্ভার ও মূল তথ্য", "সিস্টেম"),
    ("calls.billing", "কল ম্যানেজমেন্ট — কলের রেট, মাসিক বাজেট ও কর্মীর মাসিক কলের সীমা নির্ধারণ", "সিস্টেম"),
    ("api_keys.manage", "Partner API key ও MCP অ্যাক্সেস", "সিস্টেম"),
]

# Creating groups, editing roles and granting temporary data access are NOT
# permissions: they are hard-wired to the Super Admin (require_super_admin).

ALL_PERMISSION_KEYS: set[str] = {key for key, _label, _cat in PERMISSIONS}
AI_KEYS: set[str] = {key for key, _label, cat in PERMISSIONS if cat == "AI এজেন্ট ও AI চ্যাট"}

# Permissions that only a Super Admin may hand to a role that a group admin assigns.
SUPER_ONLY_PERMISSIONS = {
    "users.create", "api_keys.manage", "settings.manage", "calls.manage_providers", "calls.billing",
    "social.setup", "ai.access", "ai.setup", "ai.access_board",
    # assigning tasks / seeing everyone's tasks is the admin's job: a group admin
    # cannot hand it to a communicator (as an extra or through a custom role)
    "tasks.assign", "tasks.view_all",
    "hermes.send_external",
}
# Of the above, the ones the Super Admin may still give one member as an extra.
SUPER_GRANTABLE_EXTRAS = {"social.setup", "ai.access", "ai.setup", "tasks.assign", "tasks.view_all"}

# "new_user" is not a role you can hand out: it is the default access of an account
# that is in no group. "super_admin" is a user flag, never a group role.
BASELINE_ROLE_KEY = "new_user"
NON_ASSIGNABLE_ROLE_KEYS = {"new_user", "super_admin"}

# A brand-new account (no group yet) may only see Groups and Settings.
_NEW_USER = ["settings.view", "groups.view"]

# what the AI chat may do for a member by default (every role with the AI chat had all of it before 20 Dec 2026)
AI_CHAT_KEYS = ["ai_chat.read_data", "ai_chat.change_data", "ai_chat.send", "ai_chat.fill_form", "ai_chat.teach",
                "ai_chat.hermes", "ai_chat.web", "ai_chat.files"]
_BASE = _NEW_USER + ["ai_widget.use", "user_list.view", "chat.use"] + AI_CHAT_KEYS
MEMBER_BASELINE = list(_BASE)

_COMMUNICATOR = _BASE + [
    "events.view", "events.registrations", "guests.view", "guests.attendance", "tasks.view", "followups.view",
    "reports.view", "performance.own", "social.view", "claude.connect", "insights.view",
    # the sheets of the programs they can open (user, 29 Dec 2026). Imported sheets hold the whole group's leads and
    # stay closed to them: sees_imported_sheets
    "sheets.view",
    # Social Inbox: a communicator answers guests (their own + not yet assigned ones), enters leads, reads comments
    "social.reply", "social.comments", "social.leads", "social.export_chats",
    "knowledge.view",
    # Tasks → "+ ম্যানুয়াল লিড এন্ট্রি" (and sending their own Social Inbox leads to the task list)
    "tasks.manual_entry",
    # finer actions (v2) that every communicator had before they existed as keys
    "tasks.delete_own", "guests.programs_edit", "calls.make",
    "guests.export", "followups.export", "social.export", "events.registrations_export",
]

_ADMIN = _COMMUNICATOR + [
    "ai_analysis.use", "events.create", "events.edit", "events.publish",
    "guests.manage", "guests.view_all",  # tasks.manual_entry: from _COMMUNICATOR
    "users.create",
    "group.manage_members", "group.approve_requests", "social.manage",
    "chat.broadcast", "user_fields.manage", "banners.manage",
    "guests.delete", "tasks.assign", "tasks.delete", "events.delete", "sheets.edit", "sheets.export",
    "events.registrations_edit",
    "workflows.run", "agent_actions.review", "dashboard.view", "performance.view", "reports.feedback",
    # finer actions (v2) that came with "করণীয় এসাইন" / "রিপোর্টে মতামত" / team performance before
    "tasks.view_all", "tasks.mark_important", "events.lead_links", "events.view_unpublished",
    "stages.manage", "reports.manage_fields", "performance.manage", "users.set_limits",
    "calls.view_numbers", "calls.recordings",
    "social.view_all", "social.pin", "social.assign", "social.export_all", "social.notify",
    "knowledge.edit", "knowledge.approve",
]

# the "users" role's Social Inbox (user, 14 Dec 2026) — given once to the existing role too (marker below)
USERS_SOCIAL = ["social.view", "social.reply", "social.comments", "social.leads"]

# key -> (name, description, permissions)
DEFAULT_ROLES: dict[str, tuple[str, str, list[str]]] = {
    "new_user": ("নতুন ইউজার", "নতুন অ্যাকাউন্ট (কোনো গ্রুপে নেই)। শুধু গ্রুপ আর সেটিংস দেখতে পান।", _NEW_USER),
    # guest profiles are off by default (a Super Admin can turn them on in Roles)
    # user (14 Dec 2026): Social Inbox too — view, reply, comments, guest leads (no downloads)
    "users": ("ইউজার", "ডেটা এন্ট্রি ইউজার: করণীয় (ম্যানুয়াল লিড), ইনবক্স ও নিজের দৈনিক রিপোর্ট।",
              _BASE + ["tasks.view", "tasks.manual_entry", "reports.view"] + USERS_SOCIAL),
    "communicator": ("বাণীবাহক", "অতিথিদের সাথে যোগাযোগ, করণীয়, ফলোআপ ও রিপোর্ট দেখেন।", _COMMUNICATOR),
    "admin": ("এডমিন", "গ্রুপ এডমিন: গ্রুপের সদস্য ও অনুরোধ পরিচালনা করেন।", _ADMIN + ["hermes.send_external"]),
    "super_admin": ("সুপার এডমিন", "সবকিছু। সম্পাদনা করা যায় না।", sorted(ALL_PERMISSION_KEYS)),
}

# Accounts created before groups existed keep working, and ungrouped new users
# retain the minimum access needed to reach Groups and Settings.
LEGACY_FLOOR: dict[str, list[str]] = {
    "new_user": _NEW_USER,
    "admin": _ADMIN + ["dashboard.view", "performance.view", "users.view_contacts", "events.delete",
                       "tasks.bypass_limits", "settings.manage", "calls.manage_providers", "calls.billing"],
    "executive": _COMMUNICATOR,
    "user": DEFAULT_ROLES["users"][2],
}

# group role key -> legacy users.role string the older (not yet group-aware)
# endpoints understand.
LEGACY_ROLE_FOR = {"new_user": "new_user", "users": "user", "communicator": "executive", "admin": "executive"}


# ── Seeding ───────────────────────────────────────────────────────────────


def seed_roles(db: Session) -> None:
    """Idempotent. The default roles are created ONCE (first start); after that a role
    the Super Admin deleted stays deleted. Only the two structural roles (baseline
    `new_user` and `super_admin`) are always recreated if missing. Permissions the
    Super Admin edited are never overwritten; super_admin is always kept complete."""
    existing = {r.key: r for r in db.query(models.Role).all()}
    first_run = not existing
    for key, (name, description, perms) in DEFAULT_ROLES.items():
        role = existing.get(key)
        if role is None and (first_run or key in NON_ASSIGNABLE_ROLE_KEYS):
            role = models.Role(key=key, name=name, description=description, is_system=True)
            db.add(role)
            db.flush()
            for perm in perms:
                db.add(models.RolePermission(role_id=role.id, permission=perm))
    db.flush()  # autoflush is off; make the rows visible to the query below
    # Anyone who could see the User List keeps the Groups page (groups.view was
    # split out so a brand-new account can have Groups without the User List).
    for role in db.query(models.Role).all():
        have = _fresh_perms(db, role)
        if "user_list.view" in have and "groups.view" not in have:
            db.add(models.RolePermission(role_id=role.id, permission="groups.view"))
    # v12: roles that could already mail / broadcast get the new AI-agent task
    # permissions once (a marker keeps a Super Admin's later removal in place).
    marker = db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_workflows_v1").first()
    if marker is None:
        for role in db.query(models.Role).all():
            if role.key == "super_admin":
                continue  # completed below
            have = _fresh_perms(db, role)
            if have & {"chat.broadcast", "events.create"}:
                for perm in ("workflows.run", "agent_actions.review"):
                    if perm not in have:
                        db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_workflows_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # 20 Dec 2026: the AI chat's own access list — every role that had the AI chat gets all of it ONCE (nothing
    # changes for anyone until a Super Admin unticks one; a marker keeps later removals in place)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_ai_chat_v1").first() is None:
        db.flush()
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            if "ai_widget.use" in have:
                for perm in AI_CHAT_KEYS:
                    if perm not in have:
                        db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_ai_chat_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # v16: communicators / admins get Claude connect once (removable afterwards)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_claude_v1").first() is None:
        for role in db.query(models.Role).filter(models.Role.key.in_(["communicator", "admin"])).all():
            if "claude.connect" not in _fresh_perms(db, role):
                db.add(models.RolePermission(role_id=role.id, permission="claude.connect"))
        db.add(models.AppSetting(key="perm_seed_claude_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # v16: communicators see only the guests assigned to them. Every other role
    # keeps seeing all of its group's guests (removable afterwards on the Roles page).
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_guests_view_all_v1").first() is None:
        db.flush()  # the super_admin top-up above may have added it already
        for role in db.query(models.Role).filter(~models.Role.key.in_(["communicator", "new_user", "super_admin"])).all():
            if db.query(models.RolePermission.role_id).filter_by(role_id=role.id, permission="guests.view_all").first() is None:
                db.add(models.RolePermission(role_id=role.id, permission="guests.view_all"))
        db.add(models.AppSetting(key="perm_seed_guests_view_all_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # communicators create manual leads from the task list by default (once; removable on the Roles page)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_communicator_manual_entry_v1").first() is None:
        db.flush()
        role = db.query(models.Role).filter(models.Role.key == "communicator").first()
        if role is not None and db.query(models.RolePermission.role_id).filter_by(
                role_id=role.id, permission="tasks.manual_entry").first() is None:
            db.add(models.RolePermission(role_id=role.id, permission="tasks.manual_entry"))
        db.add(models.AppSetting(key="perm_seed_communicator_manual_entry_v1", label="internal", category="internal",
                                 is_secret=False, value="1"))
        db.flush()
    # v2 access control: the finer keys go once to every role that already had the
    # wider permission they were part of — nothing changes for anyone until a
    # Super Admin edits a role (a marker keeps later removals in place).
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_access_v2").first() is None:
        db.flush()
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            add = set()
            if "tasks.assign" in have:
                add |= {"tasks.view_all", "tasks.mark_important", "events.lead_links", "events.view_unpublished", "users.set_limits"}
            if {"guests.manage", "tasks.assign"} <= have:
                add.add("stages.manage")
            if "reports.feedback" in have:
                add.add("reports.manage_fields")
            if "performance.view" in have:
                add.add("performance.manage")
            if role.key not in ("users", "new_user"):
                add |= {"tasks.delete_own", "guests.programs_edit", "calls.make"}
            for view, export in (("guests.view", "guests.export"), ("followups.view", "followups.export"),
                                 ("social.view", "social.export"), ("events.registrations", "events.registrations_export")):
                # the users role's Social Inbox has no downloads (user, 14 Dec 2026)
                if view in have and not (role.key == "users" and export == "social.export"):
                    add.add(export)
            for perm in sorted(add - have):
                db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_access_v2", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # imported sheets hold the whole group's leads: the communicator role loses "শিট দেখা" once (user's rule
    # 2026-12-03; a Super Admin can tick it again on the Roles page)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_communicator_no_sheets_v1").first() is None:
        db.flush()
        comm = db.query(models.Role).filter(models.Role.key == "communicator").first()
        if comm is not None:
            db.query(models.RolePermission).filter(models.RolePermission.role_id == comm.id,
                                                   models.RolePermission.permission == "sheets.view").delete(synchronize_session=False)
        db.add(models.AppSetting(key="perm_seed_communicator_no_sheets_v1", label="internal", category="internal",
                                 is_secret=False, value="1"))
        db.flush()
    # … and gets it back once (user, 29 Dec 2026): it now opens program sheets only, never an imported sheet
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_communicator_program_sheets_v1").first() is None:
        comm = db.query(models.Role).filter(models.Role.key == "communicator").first()
        if comm is not None and "sheets.view" not in _fresh_perms(db, comm):
            db.add(models.RolePermission(role_id=comm.id, permission="sheets.view"))
        db.add(models.AppSetting(key="perm_seed_communicator_program_sheets_v1", label="internal", category="internal",
                                 is_secret=False, value="1"))
        db.flush()
    # বিশ্লেষণ (insights.view): every role that had a performance page gets it once (removable afterwards)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_insights_v1").first() is None:
        db.flush()
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            if have & {"performance.view", "performance.own", "dashboard.view"} and "insights.view" not in have:
                db.add(models.RolePermission(role_id=role.id, permission="insights.view"))
        db.add(models.AppSetting(key="perm_seed_insights_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # SIP numbers list: group admins get it once (removable afterwards on the Roles page)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_sip_numbers_v1").first() is None:
        db.flush()
        for role in db.query(models.Role).filter(models.Role.key == "admin").all():
            if "calls.view_numbers" not in _fresh_perms(db, role):
                db.add(models.RolePermission(role_id=role.id, permission="calls.view_numbers"))
        db.add(models.AppSetting(key="perm_seed_sip_numbers_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # call history / recordings: group admins get it once (removable afterwards)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_call_records_v1").first() is None:
        db.flush()
        for role in db.query(models.Role).filter(models.Role.key == "admin").all():
            if "calls.recordings" not in _fresh_perms(db, role):
                db.add(models.RolePermission(role_id=role.id, permission="calls.recordings"))
        db.add(models.AppSetting(key="perm_seed_call_records_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # v2.1: "লিমিট" on the Tasks page came with "করণীয় এসাইন" before
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_set_limits_v1").first() is None:
        db.flush()
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            if "tasks.assign" in have and "users.set_limits" not in have:
                db.add(models.RolePermission(role_id=role.id, permission="users.set_limits"))
        db.add(models.AppSetting(key="perm_seed_set_limits_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Keep banner management on the admin role; other roles need an explicit grant.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_banners_v1").first() is None:
        for role in db.query(models.Role).filter(models.Role.key == "admin").all():
            if db.query(models.RolePermission.role_id).filter_by(role_id=role.id, permission="banners.manage").first() is None:
                db.add(models.RolePermission(role_id=role.id, permission="banners.manage"))
        db.add(models.AppSetting(key="perm_seed_banners_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Communicators need the registration subtab for the published events in
    # their own groups. Apply this once to existing installations as well as to
    # fresh roles, while still allowing a Super Admin to remove it afterwards.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_communicator_registrations_v1").first() is None:
        # On a fresh database the permission was already inserted from
        # DEFAULT_ROLES above. The loop is only the upgrade path.
        if not first_run:
            for role in db.query(models.Role).filter(models.Role.key == "communicator").all():
                if db.query(models.RolePermission.role_id).filter_by(role_id=role.id, permission="events.registrations").first() is None:
                    db.add(models.RolePermission(role_id=role.id, permission="events.registrations"))
        db.add(models.AppSetting(key="perm_seed_communicator_registrations_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Existing communicator roles receive attendance access once. It remains a
    # normal permission that a Super Admin can remove later from Roles.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_communicator_attendance_v1").first() is None:
        if not first_run:
            for role in db.query(models.Role).filter(models.Role.key == "communicator").all():
                if db.query(models.RolePermission.role_id).filter_by(role_id=role.id, permission="guests.attendance").first() is None:
                    db.add(models.RolePermission(role_id=role.id, permission="guests.attendance"))
        db.add(models.AppSetting(key="perm_seed_communicator_attendance_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # v16: default roles get their Bangla names once — only while a role still
    # has its original English name (a Super Admin's own renaming is kept)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "role_names_bn_v1").first() is None:
        english = {"new_user": ("New User",), "users": ("Users", "User"), "communicator": ("Communicator",),
                   "admin": ("Admin",), "super_admin": ("Super Admin",)}
        for role in db.query(models.Role).filter(models.Role.key.in_(list(english))).all():
            if role.name in english[role.key]:
                role.name, role.description = DEFAULT_ROLES[role.key][0], DEFAULT_ROLES[role.key][1]
        db.add(models.AppSetting(key="role_names_bn_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # v13: the member basics used to be forced on for every group member (so the
    # Roles-page checkboxes for them did nothing). Copy them into every existing
    # role once, then they are ordinary, removable permissions.
    marker13 = db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_baseline_v13").first()
    if marker13 is None:
        for role in db.query(models.Role).all():
            if role.key in NON_ASSIGNABLE_ROLE_KEYS:
                continue
            have = _fresh_perms(db, role)
            for perm in MEMBER_BASELINE:
                if perm not in have:
                    db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_baseline_v13", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    marker14 = db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_admin_team_access_v14").first()
    if marker14 is None:
        admin_role = db.query(models.Role).filter(models.Role.key == "admin").first()
        if admin_role is not None:
            have = role_permission_set(db, admin_role.id)
            for perm in ("dashboard.view", "performance.view", "reports.feedback"):
                if perm not in have:
                    db.add(models.RolePermission(role_id=admin_role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_admin_team_access_v14", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Existing group-admin roles receive the complete day-to-day task and event
    # management set once. These stay ordinary role permissions, so a Super
    # Admin may still remove individual capabilities later from Roles.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_admin_management_v1").first() is None:
        admin_role = db.query(models.Role).filter(models.Role.key == "admin").first()
        if admin_role is not None:
            have = role_permission_set(db, admin_role.id)
            for perm in (
                "tasks.view", "tasks.assign", "tasks.delete", "tasks.manual_entry",
                "events.view", "events.create", "events.edit", "events.publish",
                "events.delete", "events.registrations", "sheets.view", "sheets.edit", "sheets.export",
            ):
                if perm not in have:
                    db.add(models.RolePermission(role_id=admin_role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_admin_management_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Group administrators need task visibility and assignment by default,
    # including on existing databases where these permissions were customized.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_group_admin_tasks_v1").first() is None:
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            if "group.manage_members" in have:
                for perm in ("tasks.view", "tasks.view_all", "tasks.assign"):
                    if perm not in have:
                        db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_group_admin_tasks_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Group Admin role: assignment is a core group-admin capability, even if a
    # later role cleanup removed view_all or a database predates the finer seed.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_group_admin_assign_v2").first() is None:
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            if role.key == "admin" or "group.manage_members" in have:
                if "tasks.assign" not in have:
                    db.add(models.RolePermission(role_id=role.id, permission="tasks.assign"))
        db.add(models.AppSetting(key="perm_seed_group_admin_assign_v2", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Group administrators may send external messages to guests in their own
    # group and global scope. Telegram destinations stay Super Admin-only.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_hermes_external_send_v1").first() is None:
        for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
            have = _fresh_perms(db, role)
            if "group.manage_members" in have and "hermes.send_external" not in have:
                db.add(models.RolePermission(role_id=role.id, permission="hermes.send_external"))
        db.add(models.AppSetting(key="perm_seed_hermes_external_send_v1", label="internal", category="internal",
                                 is_secret=False, value="1"))
        db.flush()
    # Registration lists in Programs became editable (sheets are read-only now):
    # every role that could edit events or sheets gets the new permission once.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_registrations_edit_v1").first() is None:
        if not first_run:
            for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
                have = role_permission_set(db, role.id)
                if have & {"events.edit", "sheets.edit"} and "events.registrations_edit" not in have:
                    db.add(models.RolePermission(role_id=role.id, permission="events.registrations_edit"))
        db.add(models.AppSetting(key="perm_seed_registrations_edit_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Users can submit and read their own daily report.  Add this once for
    # installations that already had the built-in Users role.
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_users_reports_v1").first() is None:
        users_role = db.query(models.Role).filter(models.Role.key == "users").first()
        if users_role is not None and "reports.view" not in role_permission_set(db, users_role.id):
            db.add(models.RolePermission(role_id=users_role.id, permission="reports.view"))
        db.add(models.AppSetting(key="perm_seed_users_reports_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # Social Inbox access was split into finer keys. Every role gets once exactly what it could
    # already do, so nothing changes until a Super Admin edits a role (the marker keeps removals).
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_social_access_v1").first() is None:
        if not first_run:
            db.flush()
            for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
                have = role_permission_set(db, role.id)
                add: set[str] = set()
                if "social.view" in have:
                    add |= {"social.view_all", "social.reply", "social.comments", "social.leads", "social.export_chats"}
                if "social.manage" in have:
                    add |= {"social.pin", "social.export_all", "social.notify"}
                if "social.manage" in have or role.key == "admin":
                    add.add("social.assign")
                for perm in sorted(add - have):
                    db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_social_access_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # AI knowledge management keys: what each role could do with the knowledge before (social.view = read,
    # social.manage = edit), given once; a Super Admin's later removals stay removed (marker)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_knowledge_v1").first() is None:
        if not first_run:
            db.flush()
            for role in db.query(models.Role).filter(models.Role.key != "super_admin").all():
                have = _fresh_perms(db, role)
                add = set()
                if "social.view" in have:
                    add.add("knowledge.view")
                if "social.manage" in have:
                    add |= {"knowledge.view", "knowledge.edit"}
                if role.key == "admin":
                    add |= {"knowledge.view", "knowledge.edit", "knowledge.approve"}
                for perm in sorted(add - have):
                    db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_knowledge_v1", label="internal", category="internal", is_secret=False, value="1"))
        db.flush()
    # the "users" role gets the Social Inbox once (user, 14 Dec 2026; removable on the Roles page)
    if db.query(models.AppSetting).filter(models.AppSetting.key == "perm_seed_users_social_v1").first() is None:
        db.flush()
        role = db.query(models.Role).filter(models.Role.key == "users").first()
        if role is not None:
            have = _fresh_perms(db, role)
            for perm in USERS_SOCIAL:
                if perm not in have:
                    db.add(models.RolePermission(role_id=role.id, permission=perm))
        db.add(models.AppSetting(key="perm_seed_users_social_v1", label="internal", category="internal",
                                 is_secret=False, value="1"))
        db.flush()
    super_role = db.query(models.Role).filter(models.Role.key == "super_admin").first()
    if super_role is not None:
        have = _fresh_perms(db, super_role)
        for perm in ALL_PERMISSION_KEYS - have:
            db.add(models.RolePermission(role_id=super_role.id, permission=perm))
    db.commit()


def backfill_legacy_users(db: Session) -> None:
    """One-time migration helper: put every pre-existing account into a default
    group with the role that matches its old `role` string."""
    seed_roles(db)
    users = db.query(models.User).filter(models.User.is_super_admin.isnot(True)).all()
    if not users:
        return
    group = db.query(models.Group).order_by(models.Group.created_at).first()
    if group is None:
        group = models.Group(name="Quantum Foundation", description="Default group (migrated from the single-organisation setup)")
        db.add(group)
        db.flush()
    roles = {r.key: r for r in db.query(models.Role).all()}
    mapping = {"admin": "admin", "executive": "communicator", "user": "users"}
    for user in users:
        role_key = mapping.get(user.role)
        if role_key is None:
            continue
        exists = (
            db.query(models.GroupMember)
            .filter(models.GroupMember.group_id == group.id, models.GroupMember.user_id == user.id)
            .first()
        )
        if not exists:
            db.add(models.GroupMember(group_id=group.id, user_id=user.id, role_id=roles[role_key].id))
    db.commit()


# ── Lookups ───────────────────────────────────────────────────────────────


def role_permission_set(db: Session, role_id: str) -> set[str]:
    rows = db.query(models.RolePermission.permission).filter(models.RolePermission.role_id == role_id).all()
    return {r[0] for r in rows}


def _fresh_perms(db: Session, role: models.Role) -> set[str]:
    """What the role has right now, including rows added earlier in this same seeding run (the cached
    `role.permissions` list does not see those, which made a later step insert a duplicate and roll
    the whole seeding back)."""
    db.flush()
    return role_permission_set(db, role.id)


def _role_perms_by_key(db: Session, key: str) -> set[str]:
    row = db.query(models.Role).filter(models.Role.key == key).first()
    return role_permission_set(db, row.id) if row else set(DEFAULT_ROLES.get(key, ("", "", []))[2])


def get_memberships(db: Session, user_id: str) -> list[models.GroupMember]:
    return (
        db.query(models.GroupMember)
        .join(models.Group, models.Group.id == models.GroupMember.group_id)
        .filter(models.GroupMember.user_id == user_id, models.Group.is_active.is_(True))
        .all()
    )


def is_ungrouped_new_user(db: Session, user: models.User) -> bool:
    return not user.is_super_admin and user.role == "new_user" and not get_memberships(db, user.id)


def get_effective_permissions(db: Session, user: models.User) -> set[str]:
    """Global permission set (used by the sidebar and by non-group endpoints).
    Memoised per DB session (= per request): endpoints ask several times."""
    memo = db.info.setdefault("qf_perm_memo", {})
    hit = memo.get(user.id)
    if hit is not None:
        return set(hit)
    perms = _compute_effective_permissions(db, user)
    memo[user.id] = frozenset(perms)
    return perms


def _compute_effective_permissions(db: Session, user: models.User) -> set[str]:
    if user.is_super_admin:
        return set(ALL_PERMISSION_KEYS)
    perms = _role_perms_by_key(db, "new_user")
    memberships = get_memberships(db, user.id)
    # Old accounts keep working: a legacy admin always keeps the old admin
    # pages; other legacy roles fall back to their old permissions only until
    # the account is in a group (after that its group role(s) decide).
    if user.role == "admin" or not memberships:
        perms |= set(LEGACY_FLOOR.get(user.role or "", []))
    # v13: a group member gets exactly what their role(s) tick — unticking
    # "Chat" or "AI Chat Widget" on the Roles page now really removes it. The
    # everyday basics were copied into every existing role once (seed_roles),
    # so nobody lost access on upgrade; new roles start with them ticked.
    for membership in memberships:
        perms |= role_permission_set(db, membership.role_id)
        perms |= {
            row.permission for row in db.query(models.GroupMemberPermission.permission).filter(
                models.GroupMemberPermission.group_id == membership.group_id,
                models.GroupMemberPermission.user_id == user.id,
            ).all()
        }
    if perms & ADMIN_ONLY and not _is_group_admin(db, user):
        perms -= ADMIN_ONLY
    # AI access per PERSON on top of the role (Roles → AI অ্যাক্সেস → ইউজার অনুযায়ী): only AI keys, only by a Super Admin
    for key, on in ai_user_overrides(db).get(user.id, {}).items():
        if key in AI_KEYS:
            (perms.add if on else perms.discard)(key)
    return perms & ALL_PERMISSION_KEYS


AI_CATEGORY = "AI এজেন্ট ও AI চ্যাট"
AI_USER_ACCESS = "ai_user_access"  # AppSetting: {user_id: {permission key: true | false}} — missing = as the role says


def ai_user_overrides(db: Session) -> dict[str, dict[str, bool]]:
    import json

    memo = db.info.setdefault("qf_ai_user_access", {})
    if "v" not in memo:
        row = db.query(models.AppSetting.value).filter(models.AppSetting.key == AI_USER_ACCESS).first()
        try:
            data = json.loads(row[0]) if row and row[0] else {}
        except ValueError:
            data = {}
        memo["v"] = data if isinstance(data, dict) else {}
    return memo["v"]


# User's rule (19 Dec 2026: "analysis page ... communicator account thake remove koro. ota sudu group admin and super
# admin er kasa thakbe"): these keys work only for a Super Admin / built-in admin / the admin of a group — even when a
# role ticks them for a communicator. The guest profile's own parts (journey, next step, program hint) stay open by
# "guests.view" (routers/insights.py: require_any_perm).
# 22 Dec 2026: "communicator call section e sudu ter nijer data dekhte parbe" — the team's calls too.
ADMIN_ONLY = frozenset({"insights.view", "calls.recordings"})


def _is_group_admin(db: Session, user: models.User) -> bool:
    """Super Admin, the built-in admin, or the admin of at least one group (its role there sees every guest:
    "guests.view_all" or "tasks.assign" — the same rule as full_guest_groups, without temporary data grants)."""
    if is_legacy_admin(user):
        return True
    return bool(managed_group_ids(db, user, "guests.view_all") or managed_group_ids(db, user, "tasks.assign"))


# Permissions that a group admin may also give one member for ONE program of
# the group (Group → member → "প্রোগ্রাম-ভিত্তিক অনুমতি"), on top of the role.
PROJECT_PERMISSIONS = [
    "events.edit", "events.publish", "events.lead_links",
    "events.registrations", "events.registrations_edit", "events.registrations_export",
    "sheets.view", "sheets.export",
]
PROJECT_PERMISSION_KEYS = set(PROJECT_PERMISSIONS)


def project_extra_permissions(db: Session, user: models.User, project_id: Optional[str]) -> set[str]:
    """Extra permissions this user was given for this one program."""
    if not project_id or user is None:
        return set()
    rows = db.query(models.ProjectMemberPermission.permission).filter(
        models.ProjectMemberPermission.project_id == project_id,
        models.ProjectMemberPermission.user_id == user.id,
    ).all()
    return {r.permission for r in rows} & PROJECT_PERMISSION_KEYS


def has_project_perm(db: Session, user: models.User, project: "models.Project | None", perm: str) -> bool:
    """`perm` for this program: from the role (global / that group) or given
    to this person for this program only."""
    if project is None:
        return has_perm(db, user, perm)
    if perm in project_extra_permissions(db, user, project.id):
        return True
    return has_perm(db, user, perm) and project_visible(db, user, project)


def has_perm(db: Session, user: models.User, perm: str) -> bool:
    return perm in get_effective_permissions(db, user)


def users_with_perm(db: Session, perm: str) -> list[models.User]:
    """Every active account that has `perm` (Super Admins included) — e.g. who gets a notification."""
    users = db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None)).all()
    return [u for u in users if has_perm(db, u, perm)]


def has_group_perm(db: Session, user: models.User, group_id: str, perm: str) -> bool:
    """Permission inside one specific group. Super Admin always passes."""
    # Built-in Admins and Super Admins may correct registrations in every
    # program, including a program that belongs to a group.
    if user.is_super_admin or user.role == "admin":
        return True
    membership = (
        db.query(models.GroupMember)
        .filter(models.GroupMember.group_id == group_id, models.GroupMember.user_id == user.id)
        .first()
    )
    if membership is None:
        return False
    extra = {
        row.permission for row in db.query(models.GroupMemberPermission.permission).filter(
            models.GroupMemberPermission.group_id == group_id,
            models.GroupMemberPermission.user_id == user.id,
        ).all()
    }
    return perm in role_permission_set(db, membership.role_id) | extra


def managed_group_ids(db: Session, user: models.User, perm: str = "group.manage_members") -> Optional[set[str]]:
    """Groups where the user holds `perm`. None means 'all groups' (Super Admin)."""
    if user.is_super_admin:
        return None
    out: set[str] = set()
    for membership in get_memberships(db, user.id):
        extra = {
            row.permission for row in db.query(models.GroupMemberPermission.permission).filter(
                models.GroupMemberPermission.group_id == membership.group_id,
                models.GroupMemberPermission.user_id == user.id,
            ).all()
        }
        if perm in role_permission_set(db, membership.role_id) | extra:
            out.add(membership.group_id)
    return out


def active_grants(db: Session, user_id: str) -> list[models.DataAccessGrant]:
    now = bd_now()
    return (
        db.query(models.DataAccessGrant)
        .filter(
            models.DataAccessGrant.grantee_id == user_id,
            models.DataAccessGrant.revoked_at.is_(None),
            models.DataAccessGrant.starts_at <= now,
            models.DataAccessGrant.expires_at > now,
        )
        .all()
    )


def visible_group_ids(db: Session, user: models.User) -> Optional[set[str]]:
    """Which groups' data this user may read.

    None                -> unrestricted (Super Admin, or an active main-database grant)
    set of group ids    -> own memberships + groups covered by an active grant
    This is THE function every data endpoint should filter with:
        ids = visible_group_ids(db, user)
        if ids is not None:
            query = query.filter(Model.group_id.in_(ids))
    """
    if user.is_super_admin:
        return None
    memo = db.info.setdefault("qf_scope_memo", {})
    if user.id in memo:
        v = memo[user.id]
        return None if v is None else set(v)
    ids = _compute_visible_group_ids(db, user)
    memo[user.id] = None if ids is None else frozenset(ids)
    return ids


def _compute_visible_group_ids(db: Session, user: models.User) -> Optional[set[str]]:
    ids = {m.group_id for m in get_memberships(db, user.id)}
    for grant in active_grants(db, user.id):
        if grant.group_id is None:
            return None
        ids.add(grant.group_id)
    return ids


def apply_group_scope(query, group_column, db: Session, user: models.User):
    """Convenience wrapper around visible_group_ids for SQLAlchemy queries."""
    ids = visible_group_ids(db, user)
    if ids is None:
        return query
    return query.filter(group_column.in_(ids)) if ids else query.filter(False)


# ── Event (project) visibility ──────────────────────────────────────────
# Global event (group_id NULL) → everyone who has event access.
# Group event → only members of that group (and Super Admin / main-DB grant).


def event_group_ids(db: Session, user: models.User) -> Optional[set[str]]:
    """Groups whose events the user may see. None = every event."""
    return visible_group_ids(db, user)


def project_visible(db: Session, user: models.User, project: "models.Project | None") -> bool:
    if project is None:
        return False
    if not project.group_id:
        return True
    ids = event_group_ids(db, user)
    return ids is None or project.group_id in ids


def open_programs_clause(db: Session, user: models.User):
    """Without "events.view_unpublished" only programs guests can still register for (None = no limit)."""
    if has_perm(db, user, "events.view_unpublished"):
        return None
    return and_(models.Project.published.is_(True),
                or_(models.Project.event_date.is_(None), models.Project.event_date >= bd_now()))


def sees_imported_sheets(db: Session, user: models.User) -> bool:
    """An imported sheet holds the whole group's leads: the communicator role's own "sheets.view" does not open it
    (user's rule 2026-12-03); another role, or a permission given to that one member, does."""
    if not has_perm(db, user, "sheets.view"):
        return False
    if is_legacy_admin(user):
        return True
    communicator = db.query(models.Role.id).filter(models.Role.key == "communicator").scalar()
    for m in get_memberships(db, user.id):
        if m.role_id != communicator and "sheets.view" in role_permission_set(db, m.role_id):
            return True
        if db.query(models.GroupMemberPermission.permission).filter(
                models.GroupMemberPermission.group_id == m.group_id, models.GroupMemberPermission.user_id == user.id,
                models.GroupMemberPermission.permission.in_(["sheets.view", "sheets.edit"])).first():
            return True
    return False


def scope_projects(query, db: Session, user: models.User, project_model=None):
    """Filter any query that includes `models.Project` to visible events."""
    project_model = project_model or models.Project
    ids = event_group_ids(db, user)
    if ids is None:
        return query
    if not ids:
        return query.filter(project_model.group_id.is_(None))
    return query.filter(or_(project_model.group_id.is_(None), project_model.group_id.in_(ids)))


def hidden_project_ids_subquery(db: Session, user: models.User):
    """SELECT id FROM projects the user may NOT see (None when all visible) —
    handy for excluding tasks/registrations of other groups' events."""
    ids = event_group_ids(db, user)
    if ids is None:
        return None
    q = db.query(models.Project.id).filter(models.Project.group_id.is_not(None))
    if ids:
        q = q.filter(models.Project.group_id.not_in(ids))
    return q.scalar_subquery()


def can_change_event(db: Session, user: models.User, project: "models.Project", perm: str) -> bool:
    """Edit / publish one event. A group event: the role in that group must have
    `perm` (being an editor in another group is not enough). A global event: the
    same people who may create global events (Super Admin / admin with `perm`)."""
    if user.is_super_admin:
        return True
    if perm in project_extra_permissions(db, user, project.id):
        return True
    if project.group_id:
        return has_group_perm(db, user, project.group_id, perm)
    return user.role == "admin" and has_perm(db, user, perm)


def can_edit_registrations(db: Session, user: models.User, project: "models.Project") -> bool:
    """Edit the answers of a program's registrations (Programs → Registrations).
    A group program: the role in that group must hold the permission."""
    # Built-in Admins and Super Admins may correct registrations in every
    # program, including a program that belongs to a group.
    if user.is_super_admin or user.role == "admin":
        return True
    if "events.registrations_edit" in project_extra_permissions(db, user, project.id):
        return True
    if project.group_id:
        return has_group_perm(db, user, project.group_id, "events.registrations_edit")
    return has_perm(db, user, "events.registrations_edit")


def can_create_event(db: Session, user: models.User, group_id: Optional[str]) -> bool:
    """Global events: Super Admin or a (legacy) admin with events.create.
    Group events: Super Admin, or a member whose role *in that group* has
    events.create."""
    if user.is_super_admin:
        return True
    if not group_id:
        return user.role == "admin" and has_perm(db, user, "events.create")
    return has_group_perm(db, user, group_id, "events.create")


def event_create_groups(db: Session, user: models.User) -> Optional[set[str]]:
    """Groups the user can create events for (None = all + global)."""
    if user.is_super_admin:
        return None
    return managed_group_ids(db, user, "events.create")


MAX_SUPER_ADMINS = 4  # user's rule: never more than 4 (active) Super Admins


def count_super_admins(db: Session) -> int:
    return db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True)).count()


def check_super_admin_room(db: Session) -> None:
    """400 when there are already MAX_SUPER_ADMINS active Super Admins (adding / reactivating one more)."""
    if count_super_admins(db) >= MAX_SUPER_ADMINS:
        raise HTTPException(status_code=400, detail=f"সর্বোচ্চ {MAX_SUPER_ADMINS} জন সুপার এডমিন থাকতে পারেন। "
                                                    "নতুন কাউকে করতে আগে একজনের সুপার এডমিন রোল সরান।")


def sync_legacy_role(db: Session, user: models.User) -> None:
    """Keep users.role in step with group memberships for accounts that are not
    legacy admins, so the older role-based endpoints keep working."""
    if user.is_super_admin or user.role == "admin":
        return
    best = "new_user"
    rank = {"new_user": 0, "user": 1, "executive": 2}
    for membership in get_memberships(db, user.id):
        role = db.query(models.Role).filter(models.Role.id == membership.role_id).first()
        legacy = LEGACY_ROLE_FOR.get(role.key if role else "", "executive")
        if rank[legacy] > rank[best]:
            best = legacy
    user.role = best


# ── FastAPI dependencies ──────────────────────────────────────────────────


def require_perm(perm: str):
    """Dependency factory: 403 unless the user holds `perm` globally."""
    assert perm in ALL_PERMISSION_KEYS, f"Unknown permission: {perm}"

    def dependency(
        current_user: models.User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> models.User:
        if not has_perm(db, current_user, perm):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই কাজের অনুমতি আপনার নেই")
        return current_user

    return dependency


def require_admin_or_perm(perm: str):
    """Dependency: legacy admins (role "admin", incl. Super Admin) keep the access
    they always had; anyone else needs `perm` from a role. Purely additive, so
    introducing a new fine-grained permission never locks an existing admin out."""
    assert perm in ALL_PERMISSION_KEYS, f"Unknown permission: {perm}"

    def dependency(
        current_user: models.User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> models.User:
        if current_user.role == "admin" or current_user.is_super_admin or has_perm(db, current_user, perm):
            return current_user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই কাজের অনুমতি আপনার নেই")

    return dependency


def is_legacy_admin(user: models.User) -> bool:
    return bool(user.is_super_admin or user.role == "admin")


def require_any_perm(*perms: str):
    """Dependency: Super Admin / legacy admin, or ANY of `perms` from a role."""
    for perm in perms:
        assert perm in ALL_PERMISSION_KEYS, f"Unknown permission: {perm}"

    def dependency(
        current_user: models.User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> models.User:
        if is_legacy_admin(current_user):
            return current_user
        have = get_effective_permissions(db, current_user)
        if any(p in have for p in perms):
            return current_user
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই কাজের অনুমতি আপনার নেই")

    return dependency


def sees_all_tasks(db: Session, user: models.User) -> bool:
    """Everyone's tasks / follow-ups, not only one's own: the "সবার করণীয় দেখা"
    permission (until v2 this came with "করণীয় এসাইন")."""
    return "tasks.view_all" in get_effective_permissions(db, user)


def require_super_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    if not current_user.is_super_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="শুধু Super Admin এই কাজ করতে পারবেন")
    return current_user


# ── Serialisation ─────────────────────────────────────────────────────────


def build_user_out(db: Session, user: models.User) -> schemas.UserOut:
    """UserOut plus effective permissions and group memberships (for /me, login)."""
    out = schemas.UserOut.model_validate(user)
    out.effective_permissions = sorted(get_effective_permissions(db, user))
    for row in db.query(models.ProjectMemberPermission).filter(models.ProjectMemberPermission.user_id == user.id).all():
        out.project_permissions.setdefault(row.project_id, []).append(row.permission)
    memberships = []
    for m in get_memberships(db, user.id):
        role = db.query(models.Role).filter(models.Role.id == m.role_id).first()
        memberships.append(
            schemas.MembershipBrief(
                group_id=m.group_id,
                group_name=m.group.name if m.group else "",
                role_id=m.role_id,
                role_key=role.key if role else "",
                role_name=role.name if role else "",
                effective_permissions=sorted(
                    role_permission_set(db, m.role_id)
                    | {
                        row.permission for row in db.query(models.GroupMemberPermission.permission).filter(
                            models.GroupMemberPermission.group_id == m.group_id,
                            models.GroupMemberPermission.user_id == user.id,
                        ).all()
                    }
                ),
            )
        )
    out.memberships = memberships
    return out


# ── Guests (customers) and project-less tasks: group scope (v15) ─────────────

GLOBAL_SCOPE = ""  # customer_groups.group_id of guests shared with every group


def customer_scope_clause(db: Session, user: models.User, customer_id_column=None):
    """SQL condition "this guest is visible to the user", or None when the user
    sees every guest (Super Admin / main-database grant). Use it on any query
    that returns guests: q = q.filter(clause) if clause is not None."""
    from sqlalchemy import exists

    from sqlalchemy import and_

    ids = event_group_ids(db, user)
    column = customer_id_column if customer_id_column is not None else models.Customer.id
    # the user's own guests: one small set via the tasks.assigned_to index
    # (a per-guest EXISTS over tasks took minutes on 10k guests)
    own = None if sees_all_guests(db, user) else column.in_(
        db.query(models.Task.customer_id).filter(
            models.Task.assigned_to == user.id, models.Task.customer_id.is_not(None),
        ).distinct().scalar_subquery()
    )
    if ids is None:
        return own
    allowed = sorted(set(ids) | {GLOBAL_SCOPE})
    group = exists().where(models.CustomerGroup.customer_id == column, models.CustomerGroup.group_id.in_(allowed))

    def task_scope(group_ids: Optional[set[str]], assigned_only: bool):
        # a guest is another group's only through ITS OWN group: a task / event without a group no longer makes the
        # guest global by itself (user's rule) — global is the explicit switch, CustomerGroup(group_id=GLOBAL_SCOPE)
        # (set_customer_global). The person a guest's task is assigned to always reaches the guest.
        task_filters = [models.Task.customer_id == column]
        if group_ids is not None and not assigned_only:
            task_groups = sorted(set(group_ids))
            project_ids = db.query(models.Project.id).filter(models.Project.group_id.in_(task_groups or [""]))
            task_group = or_(
                and_(models.Task.project_id.is_(None), models.Task.group_id.in_(task_groups or [""])),
                and_(models.Task.project_id.is_not(None), models.Task.project_id.in_(project_ids)),
            )
            task_filters.append(task_group)
        if assigned_only:
            task_filters.append(models.Task.assigned_to == user.id)
        return column.in_(
            db.query(models.Task.customer_id)
            .filter(*task_filters)
            .distinct()
            .scalar_subquery()
        )

    if own is None:
        # an admin sees every guest only in the group(s) they are admin in (and the global ones); in a group
        # where they are a communicator, only the guests assigned to them
        full = full_guest_groups(db, user)
        if full is not None and set(ids) - full:
            mine = column.in_(db.query(models.Task.customer_id).filter(
                models.Task.assigned_to == user.id, models.Task.customer_id.is_not(None)).distinct().scalar_subquery())
            full_group = exists().where(models.CustomerGroup.customer_id == column,
                                        models.CustomerGroup.group_id.in_(sorted(full | {GLOBAL_SCOPE})))
            task_groups = or_(
                task_scope(full, assigned_only=False),
                task_scope(set(ids), assigned_only=True),
            )
            return or_(full_group, and_(group, mine), task_groups)
        return or_(group, task_scope(full, assigned_only=False))
    return or_(and_(group, own), task_scope(set(ids), assigned_only=True))


def full_guest_groups(db: Session, user: models.User) -> Optional[set[str]]:
    """Groups in which the user sees every guest (role IN that group has "guests.view_all" or
    "tasks.assign"). None = every group (Super Admin / built-in admin / whole-database grant)."""
    if user.is_super_admin or is_legacy_admin(user):
        return None
    groups = set(managed_group_ids(db, user, "guests.view_all") or set()) | set(managed_group_ids(db, user, "tasks.assign") or set())
    for grant in active_grants(db, user.id):
        if grant.group_id is None:
            return None
        groups.add(grant.group_id)
    return groups


def sees_all_guests(db: Session, user: models.User) -> bool:
    """Every guest of the user's groups — or (communicators) only the guests
    that have a task assigned to them."""
    if user.is_super_admin or is_legacy_admin(user):
        return True
    return bool({"guests.view_all", "tasks.assign"} & get_effective_permissions(db, user))


def customer_visible(db: Session, user: models.User, customer_id: str) -> bool:
    # a lead the person entered themself is in their করণীয় list (own entry), so its guest profile opens for
    # them too — the profile's history still shows only what their own scope allows (guests._visible_history)
    if db.query(models.Task.id).filter(
        models.Task.customer_id == customer_id,
        or_(models.Task.created_by == user.id, models.Task.assigned_to == user.id),  # own entry / assigned to them
    ).first() is not None:
        return True
    if not sees_all_guests(db, user) and db.query(models.Task.id).filter(
        models.Task.customer_id == customer_id, models.Task.assigned_to == user.id,
    ).first() is None:
        return False
    ids = event_group_ids(db, user)
    if ids is None:
        return True
    clause = customer_scope_clause(db, user)
    query = db.query(models.Customer.id).filter(models.Customer.id == customer_id)
    return (query.filter(clause) if clause is not None else query).first() is not None


def is_customer_assignee(db: Session, user: models.User, customer_id: str) -> bool:
    """A task of this guest is assigned to this person (the guest's communicator)."""
    return db.query(models.Task.id).filter(
        models.Task.customer_id == customer_id, models.Task.assigned_to == user.id).first() is not None


def may_edit_customer(db: Session, user: models.User, customer_id: str) -> bool:
    """User's rule (19 Dec 2026): the guest's profile may be edited by whoever has "guests.manage" (and sees the
    guest) AND by the communicator the guest is assigned to — even without "guests.manage"."""
    if not customer_visible(db, user, customer_id):
        return False
    return has_perm(db, user, "guests.manage") or is_customer_assignee(db, user, customer_id)


def is_any_group_admin_for_guests(db: Session, user: models.User) -> bool:
    """User's rule: the admin of ANY group may OPEN every guest profile (read only — no edit, no follow-up tab).
    "Admin" = sees every guest in at least one of their groups (full_guest_groups), or Super Admin."""
    groups = full_guest_groups(db, user)
    return groups is None or bool(groups)


def customer_view_clause(db: Session, user: models.User):
    """Filter for the guest LIST (অতিথি প্রোফাইল): every guest for a group admin (read only outside their own
    group), else the person's own scope (customer_scope_clause). None = no filter."""
    if is_any_group_admin_for_guests(db, user):
        return None
    return customer_scope_clause(db, user)


def customer_access(db: Session, user: models.User, customer_id: str) -> Optional[str]:
    """"full" = may edit the guest and see / give follow-ups (Super Admin, an admin of the guest's group, the person
    the guest is assigned to, a global guest); "view" = another group's admin: profile read only; None = not at all."""
    if customer_visible(db, user, customer_id):
        return "full"
    if is_any_group_admin_for_guests(db, user):
        return "view"
    return None


def is_customer_global(db: Session, customer_id: str) -> bool:
    return db.get(models.CustomerGroup, (customer_id, GLOBAL_SCOPE)) is not None


def set_customer_global(db: Session, customer_id: str, on: bool) -> None:
    """The "সব গ্রুপ (Global)" switch of a guest (Super Admin): on = every group sees and works with the guest."""
    row = db.get(models.CustomerGroup, (customer_id, GLOBAL_SCOPE))
    if on and row is None:
        db.add(models.CustomerGroup(customer_id=customer_id, group_id=GLOBAL_SCOPE))
    elif not on and row is not None:
        db.delete(row)
    db.flush()


def link_customer(db: Session, customer_id: Optional[str], group_id: Optional[str]) -> None:
    """Let a group see a guest (idempotent). group_id None/"" = everyone — but only for a guest that belongs to no
    group yet: a group's guest never becomes global by itself (a group-less lead / partner lead); only the Super
    Admin's switch (set_customer_global) makes it global."""
    if not customer_id:
        return
    gid = group_id or GLOBAL_SCOPE
    if gid == GLOBAL_SCOPE and db.query(models.CustomerGroup.customer_id).filter(
            models.CustomerGroup.customer_id == customer_id).first() is not None:
        return
    if db.get(models.CustomerGroup, (customer_id, gid)) is None:
        db.add(models.CustomerGroup(customer_id=customer_id, group_id=gid))
        db.flush()


def actor_group_id(db: Session, user: Optional[models.User], requested: Optional[str] = None) -> Optional[str]:
    """Owner group for something a person creates without an event (a guest, a
    manual lead). `requested` must be one of their groups; otherwise their
    first group. None for people who see everything (the record is global)."""
    if user is None:
        return None
    ids = event_group_ids(db, user)
    if requested:
        if ids is None or requested in ids:
            return requested
        raise HTTPException(status_code=403, detail="এই group-এ যোগ করার অনুমতি নেই")
    if ids is None:
        return None
    member = sorted(m.group_id for m in get_memberships(db, user.id))
    return member[0] if member else (sorted(ids)[0] if ids else None)
