"""The AI agent's map of the software: every page, settings section and
common "how do I …" task, with the route to open it and who may see it.

`resolve(db, user, message)` turns a question like "SIP কোথায় সেট করব?",
"payment setting-এ নিয়ে যাও", "Orientation event-এর sheet খোলো" or
"01712345678 guest-টা দেখাও" into ranked destinations the chat can show as
buttons (and open directly when the user asked to be taken there). Only
places the user is allowed to open are ever returned.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy.orm import Session

from .. import models, permissions

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


@dataclass
class Place:
    key: str
    title: str                      # shown on the button
    route: str
    desc: str                       # what you can do there (one line, Bengali)
    keywords: tuple[str, ...]
    perm: Optional[str] = None      # permission key needed (None = everyone signed in)
    admin_only: bool = False        # legacy admin role or Super Admin
    super_only: bool = False
    steps: tuple[str, ...] = ()     # how-to, shown when the user asks "কিভাবে"
    area: str = "page"              # page | settings | tab


PLACES: list[Place] = [
    # ── main pages ──
    Place("home", "Home", "/admin", "শুরুর পেজ (Communicator-দের জন্য Tasks)", ("home", "হোম", "মেইন পেজ", "প্রথম পেজ", "dashboard home")),
    Place("sections", "সব Section", "/admin/home", "Phone-এ সব section-এর grid", ("সব section", "all section", "menu", "মেনু", "সব মেনু")),
    Place("overview", "Overview (Dashboard)", "/admin/overview", "গতকাল/আজকের registration, lead source, stage summary, communicator-দের কাজ",
          ("overview", "dashboard", "ড্যাশবোর্ড", "ওভারভিউ", "সারসংক্ষেপ", "summary"), admin_only=True, perm="dashboard.view"),
    Place("events", "Events", "/admin/events", "Event তৈরি, publish/unpublish, global বা group event",
          ("event", "events", "ইভেন্ট", "প্রোগ্রাম", "program", "অনুষ্ঠান", "project", "প্রজেক্ট"), perm="events.view",
          steps=("Events পেজে “+ নতুন Event তৈরি করুন” চাপুন", "নাম দিন, Global নাকি কোন group-এর event বেছে নিন", "Create → Event tab-এ শিরোনাম/তারিখ/স্থান দিন",
                 "Form Fields tab-এ প্রশ্ন সাজান", "Settings tab-এ payment/email ঠিক করুন", "উপরে Publish চাপলে registration link চালু")),
    Place("tasks", "Tasks", "/admin/tasks", "New leads, pending, follow-up, completed task; assign, call, follow-up form",
          ("task", "tasks", "টাস্ক", "কাজ", "লিড", "lead", "leads", "new lead", "assign", "এসাইন"), perm="tasks.view",
          steps=("Tasks খুলুন", "উপরের tab থেকে New Leads / Pending / Follow-ups / Completed বাছুন", "Task-এ Open চাপুন → Call করুন → Follow-up form পূরণ করে Submit")),
    Place("followups", "Follow-ups", "/admin/followups", "সব follow-up, তারিখ অনুযায়ী খোঁজা",
          ("follow-up", "followup", "follow up", "ফলোআপ", "ফলো-আপ", "ফলো আপ"), perm="followups.view"),
    Place("guests", "Guest Profile", "/admin/customers", "সব guest-এর profile, খোঁজা (নাম/ফোন/ইমেইল/Reg ID), CSV/PDF",
          ("guest", "guests", "গেস্ট", "অতিথি", "customer", "গ্রাহক", "guest profile", "গেস্ট প্রোফাইল"), perm="guests.view"),
    Place("reports", "Reports", "/admin/reports", "দৈনিক রিপোর্ট লেখা ও দেখা", ("report", "reports", "রিপোর্ট", "প্রতিবেদন", "daily report", "দৈনিক রিপোর্ট"), perm="reports.view"),
    Place("report_form", "Reports → নতুন রিপোর্ট (ফর্ম)", "/admin/reports?view=form", "আজকের দৈনিক রিপোর্ট লেখার ফর্ম সরাসরি খোলে",
          ("নতুন রিপোর্ট", "রিপোর্ট লিখব", "রিপোর্ট লেখা", "রিপোর্ট জমা", "রিপোর্ট পূরণ", "report likhbo", "report joma", "report fillup", "new report"),
          perm="reports.view", steps=("রিপোর্ট → নতুন রিপোর্ট", "ঘরগুলো দেখে নিন — AI চ্যাটকে বললে সে লিখে দেয়", "নিজে জমা দিন চাপুন")),
    Place("activity", "রিপোর্ট → দৈনিক পরিবর্তন", "/admin/activity", "দিনে কী কী বদলেছে — করণীয়, লিড, অতিথি, সেটিং, সফটওয়্যার আপডেট; দিনের সারাংশ",
          ("দৈনিক পরিবর্তন", "পরিবর্তন", "কী বদলেছে", "change log", "changelog", "activity", "অ্যাক্টিভিটি", "daily changes",
           "দিনের সারাংশ", "daily digest", "software update", "সফটওয়্যার আপডেট", "ajker change", "audit"), perm="reports.view",
          steps=("বাম মেনু → রিপোর্ট → উপরে “দৈনিক পরিবর্তন”", "বাঁয়ের তালিকা থেকে দিন বাছুন", "উপরে সারাংশ, নিচে প্রতিটি পরিবর্তন (কে, কখন, কোন ঘর)")),
    Place("insights", "সেটিংস → বিশ্লেষণ", "/admin/settings?open=insights", "ফানেল (লিড → রেজিস্ট্রেশন), উৎস, লিড স্কোর ও পরের করণীয়, টিমের মান, প্রোগ্রামের পূর্বাভাস, জেলা, অতিথির প্রশ্ন ও মনোভাব, ডুপ্লিকেট, সেগমেন্ট, মতামত (NPS)",
          ("বিশ্লেষণ", "analysis", "analytics", "insights", "funnel", "ফানেল", "conversion", "রূপান্তর", "lead score", "লিড স্কোর",
           "hot lead", "হট লিড", "forecast", "পূর্বাভাস", "segment", "সেগমেন্ট", "nps", "মতামত", "duplicate", "ডুপ্লিকেট",
           "sentiment", "মনোভাব", "কোন পেজ থেকে লিড", "উৎস", "জেলা", "সাপ্তাহিক সারাংশ"), perm="insights.view",
          steps=("বাম মেনু → সেটিংস → বিশ্লেষণ", "উপরের ট্যাব থেকে অংশ বাছুন (ফানেল, উৎস, লিড স্কোর…)", "সময় বাছুন: ৭ / ৩০ / ৯০ দিন বা নিজের তারিখ")),
    Place("insights_progress", "সেটিংস → বিশ্লেষণ → অগ্রগতি", "/admin/settings?open=insights&tab=progress",
          "বাণীবাহকের পরামর্শ (Suggestion) থেকে কতজন সেই প্রোগ্রামে গেলেন, উপস্থিত হলেন, ফি দিলেন (পেইড কাউন্সেলিং, সেশন), সংক্ষিপ্ত নোট, কারা এখনো যোগ দেননি",
          ("অগ্রগতি", "progress report", "প্রগ্রেস রিপোর্ট", "guest progress", "অতিথির অগ্রগতি", "suggestion report", "পরামর্শ",
           "কতজন interested", "paid counselling", "পেইড কাউন্সেলিং", "কাউন্সেলিং", "ogrogoti", "koto jon program e gelo",
           "short note", "সংক্ষিপ্ত নোট"), perm="insights.view",
          steps=("বাম মেনু → সেটিংস → বিশ্লেষণ → অগ্রগতি", "সময় বাছুন; দরকারে একজন বাণীবাহক বাছুন",
                 "পরামর্শ ও বাণীবাহক অনুযায়ী টেবিল, নোট কপি, নিচে যাঁরা এখনো যোগ দেননি")),
    Place("sheets", "প্রোগ্রাম → শিট", "/admin/events?tab=sheets", "প্রোগ্রামের registration spreadsheet দেখা / export এবং আলাদা file বা public Google Sheet import ও sync",
          ("sheet", "sheets", "শিট", "spreadsheet", "excel", "এক্সেল", "import", "ইমপোর্ট", "google sheet", "গুগল শিট"), perm="sheets.view"),
    Place("groups", "Groups", "/admin/groups", "Group তৈরি, member, join request, group details",
          ("group", "groups", "গ্রুপ", "দল", "join request", "জয়েন রিকোয়েস্ট", "member", "মেম্বার", "সদস্য"), perm="groups.view",
          steps=("Groups খুলুন", "Group card-এ ⋯ → Members manage", "User খুঁজে role দিয়ে Add করুন")),
    Place("social", "Social Inbox", "/admin/social", "Messenger / WhatsApp message, auto-reply, lead", ("social", "inbox", "messenger", "whatsapp", "ফেসবুক", "facebook", "সোশ্যাল", "ইনবক্স", "মেসেঞ্জার", "হোয়াটসঅ্যাপ"), perm="social.view"),
    Place("social_page_tools", "Social Inbox → পেজ টুলস", "/admin/social?tab=page_tools", "কথোপকথনের লেবেল বানানো, চ্যাট শুরুর বাটন / ice breaker / মেনু, কমেন্ট কী-ওয়ার্ড ফিল্টার", ("label", "লেবেল", "ice breaker", "আইস ব্রেকার", "persistent menu", "মেনু", "get started", "কমেন্ট ফিল্টার", "comment filter", "keyword", "কী-ওয়ার্ড", "page tools", "পেজ টুলস"), perm="social.manage"),
    Place("social_page_insights", "Social Inbox → পেজ ইনসাইট", "/admin/social?tab=page_insights", "আজ কতজন মেসেজ দিলেন, কতজন নতুন, কয়টি পোস্টে কমেন্ট; Facebook Page ও Instagram-এর ফলোয়ার, রিচ, ভিউ, এনগেজমেন্ট — দিনভিত্তিক", ("ajke koto jon message dilo", "আজ কতজন মেসেজ দিয়েছে", "আজ কতজন নতুন মেসেজ", "koto post e comment", "আজকের কমেন্ট কত", "page insights", "পেজ ইনসাইট", "follower", "ফলোয়ার", "reach", "রিচ", "views", "ভিউ", "engagement", "এনগেজমেন্ট"), perm="social.view"),
    Place("social_youtube", "Social Inbox → পোস্ট → YouTube", "/admin/social?tab=posts&src=youtube", "যুক্ত YouTube চ্যানেলের ভিডিও, প্রতিটি ভিডিওর কমেন্ট দেখা ও চ্যানেলের নামে উত্তর", ("youtube", "ইউটিউব", "youtube comment", "ইউটিউব কমেন্ট", "ভিডিওর কমেন্ট", "youtube video"), perm="social.comments"),
    Place("social_reviews", "Social Inbox → রিভিউ", "/admin/social?tab=reviews", "Facebook Page-এর সুপারিশ / রিভিউ পড়া ও উত্তর", ("review", "রিভিউ", "recommendation", "সুপারিশ", "rating", "রেটিং"), perm="social.comments"),
    Place("social_notify", "Social Inbox → জানানোর তালিকা", "/admin/social?tab=notify", "পরে জানতে চাওয়া অতিথিদের বিষয় অনুযায়ী তালিকা; আপডেট এলে জানানো, সম্পন্ন", ("notify list", "notify", "জানানোর তালিকা", "পরে জানাবেন", "pore janaben", "অপেক্ষার তালিকা", "waiting list", "নোটিফাই", "জানানো বাকি"), perm="social.view"),
    Place("social_blocked", "Social Inbox → ব্লক লিস্ট", "/admin/social?tab=blocked", "ব্লক করা অতিথির তালিকা: কেন, কখন ও কে ব্লক করেছে; ব্লক তুলে নেওয়া", ("block list", "blocked list", "blocklist", "block", "blocked", "unblock", "ব্লক", "ব্লক লিস্ট", "ব্লক তালিকা", "আনব্লক", "ব্লক তোলা", "block guest", "blocked guest"), perm="social.view"),
    Place("calls_live", "কল → লাইভ কল", "/admin/calls?tab=live", "এখন কে কার সাথে কথা বলছেন, কে কার জন্য অপেক্ষায়, কতক্ষণ ধরে",
          ("live call", "লাইভ কল", "ke kar sathe kotha bolche", "কে কার সাথে কথা বলছে", "ke call e ache", "ke waiting e ache", "কে অপেক্ষায় আছে", "koto khon waiting"),
          perm="calls.make", steps=("বাম মেনু → কল খুলুন", "উপরে লাইভ কল ট্যাব চাপুন")),
    Place("call_live_text", "কল → রেট ও সীমা → লাইভ লেখা", "/admin/calls?tab=settings", "কলের কার্ডে লাইভ লেখা বোতাম রাখা / সরানো (কল চলার সময় বোতামটি চাপলে দুজনের কথা লেখা দেখায়)",
          ("লাইভ লেখা", "live lekha", "live text", "live transcription", "call transcription", "কলের কথা লেখা", "kotha bolar somoy text"), super_only=True, area="tab",
          steps=("বাম মেনু → কল খুলুন", "উপরে রেট ও সীমা ট্যাব চাপুন", "কল রেকর্ডিং কার্ডের নিচে কল চলার সময় লাইভ লেখা চালু / বন্ধ করুন")),
    Place("calls", "কল ম্যানেজমেন্ট", "/admin/calls", "SIP ট্রাঙ্কের সব কল — লাইভ কল, কল রেকর্ড ও বিস্তারিত, কর্মী ট্র্যাকিং, মাসিক বিল, রেট ও সীমা",
          ("কল ম্যানেজমেন্ট", "call management", "call record", "কল রেকর্ড", "call history", "কলের ইতিহাস", "call bill", "কলের বিল", "মাসিক বিল",
           "call rate", "কল রেট", "employee tracking", "কর্মী ট্র্যাকিং", "cdr", "call cost", "কলের খরচ", "call limit", "কলের সীমা"),
          perm="calls.make",
          steps=("বাম মেনু → কল ম্যানেজমেন্ট খুলুন", "উপরে সময় বাছুন (আজ / ৭ দিন / এই মাস …)", "কল রেকর্ড ট্যাবে কলে চাপলে বিস্তারিত, রেকর্ডিং ও নোট",
                 "কর্মী ট্র্যাকিং ট্যাবে কে কত কল ও কত মিনিট কথা বলেছেন", "মাসিক বিল ট্যাবে মাস বেছে খরচ ও বিল CSV", "রেট ও সীমা ট্যাবে প্রতি মিনিটের রেট, ভ্যাট, বাজেট ও কর্মীর সীমা")),
    Place("call_recents", "কল → কল তালিকা", "/admin/calls?tab=recents", "কে কাকে কবে কখন কল করেছেন — ফোনের Recents-এর মতো তালিকা, মিসড কল, কন্টাক্টে যোগ ও ট্যাগ",
          ("কল তালিকা", "call list", "recents", "recent calls", "সাম্প্রতিক কল", "kol talika", "ডায়ালার", "dialer", "missed call", "মিসড কল",
           "ডায়াল প্যাড", "dial pad", "dialpad", "manual call", "কলের ট্যাগ", "call tag", "call waiting", "কল ওয়েটিং", "busy tone", "ringback", "কল দিলে শব্দ", "call hold", "কল হোল্ড", "অপেক্ষায় রাখা কল", "waiting call list", "কন্টাক্টে যোগ", "add to contacts", "add contact"),
          perm="calls.make", area="tab",
          steps=("বাম মেনু → কল খুলুন — প্রথম ট্যাব কল তালিকা", "সারিতে সময়ের নিচে কতক্ষণ কথা হয়েছে; চাপলে কল ও হিস্ট্রি", "কথা চলার সময় কলের কার্ডে ⏸ অপেক্ষায় রাখুন — অপেক্ষায় থাকা কলের তালিকা কার্ডের নিচে", "নম্বর সেভ করতে কন্টাক্টে যোগ করুন, চিহ্ন দিতে ট্যাগ যোগ", "নতুন নম্বরে কল: নিচে ডানের কার্ডে সবুজ ডায়াল প্যাড আইকন")),
    Place("chat", "Chat", "/admin/chat", "টিমের সাথে direct / group chat", ("chat", "চ্যাট", "message", "মেসেজ", "inbox chat"), perm="chat.use"),
    Place("ai", "Ask AI", "/admin/agent-actions?tab=chat", "AI-কে ডেটা নিয়ে প্রশ্ন, ফিল্টার করা তালিকা, Google Sheet", ("ai chat", "ask ai", "এআই"), perm="ai_widget.use"),
    # ── tabs inside pages ──
    Place("tasks_new", "Tasks → নতুন লিড", "/admin/tasks?tab=unassigned", "এসাইন না হওয়া নতুন লিড", ("new lead", "নতুন লিড", "unassigned", "এসাইন হয়নি", "এসাইন করা হয়নি"), perm="tasks.assign", area="tab"),
    Place("tasks_pending", "Tasks → বাকি", "/admin/tasks?tab=pending", "বাকি করণীয়", ("pending task", "বাকি করণীয়", "বাকি কাজ", "pending"), perm="tasks.view", area="tab"),
    Place("tasks_followups", "Tasks → ফলোআপ", "/admin/tasks?tab=followups", "আজকের ও বাকি পড়া ফলোআপ", ("today follow", "আজকের ফলোআপ", "due follow", "ফলোআপ ট্যাব"), perm="tasks.view", area="tab"),
    Place("tasks_done", "Tasks → সম্পন্ন", "/admin/tasks?tab=completed", "সম্পন্ন করণীয়", ("completed task", "সম্পন্ন করণীয়", "সম্পন্ন কাজ"), perm="tasks.view", area="tab"),
    Place("data_entries", "Tasks → ইউজার এন্ট্রি", "/admin/tasks?tab=data_entries", "হাতে দেওয়া লিড — কে কোন এন্ট্রি দিয়েছেন, কে কতগুলো",
          ("manual entry", "manual lead", "ম্যানুয়াল", "হাতে এন্ট্রি", "হাতে লিড", "ইউজার এন্ট্রি", "data entry", "ডেটা এন্ট্রি", "কে কোন এন্ট্রি"), perm="tasks.assign", area="tab",
          steps=("Tasks খুলুন", "“ইউজার এন্ট্রি” tab বাছুন", "উপরের তালিকায় কারো নাম চাপলে শুধু তার এন্ট্রি দেখাবে")),
    Place("manual_lead_new", "Tasks → + লিড এন্ট্রি", "/admin/tasks", "নতুন লিড হাতে এন্ট্রি (একই নম্বর/ইমেইল আগে থাকলে সতর্ক করবে)",
          ("নতুন লিড এন্ট্রি", "লিড এন্ট্রি দিব", "lead entry", "add lead", "লিড যোগ"), perm="tasks.manual_entry",
          steps=("Tasks খুলুন", "উপরে “+ লিড এন্ট্রি” চাপুন", "নাম ও মোবাইল দিন — আগে থাকলে সতর্কবার্তা আসবে", "সংরক্ষণ করুন")),
    Place("overview_activity", "Overview → কার্যক্রম", "/admin/overview", "সময় অনুযায়ী (আজ/আগের দিন/সপ্তাহ/মাস/বছর) প্রোগ্রাম, হাতে এন্ট্রি ও কে কার সাথে যোগাযোগ করেছেন",
          ("communication list", "যোগাযোগের তালিকা", "কে কতজনের সাথে", "কার সাথে যোগাযোগ", "activity", "কার্যক্রম"), perm="dashboard.view"),
    Place("users", "Users Profile", "/admin/users", "সব user-এর profile, নতুন account, group-এ যোগ",
          ("user", "users", "ইউজার", "ব্যবহারকারী", "users profile", "account", "অ্যাকাউন্ট", "communicator list", "কমিউনিকেটর তালিকা", "staff", "স্টাফ"), perm="user_list.view",
          steps=("Users Profile খুলুন", "“+ নতুন অ্যাকাউন্ট” চাপুন (admin)", "Card-এ group আইকন চাপলে group-এ যোগ করা যায়")),
    Place("ai_video_library", "AI এজেন্ট → নলেজ বেস → ভিডিও লাইব্রেরি", "/admin/agent-actions?tab=social&s=videos",
          "YouTube চ্যানেল / প্লেলিস্ট / ভিডিও বা অন্য সাইটের ভিডিওর লিংক যোগ করা; ভিডিও শিটে আসে, AI খুঁজে দেয়; YouTube API কী, AI সারাংশ",
          ("ভিডিও লাইব্রেরি", "video library", "youtube", "ইউটিউব", "youtube channel", "ইউটিউব চ্যানেল", "playlist", "প্লেলিস্ট",
           "video link", "ভিডিও লিংক", "video jog", "ভিডিও যোগ", "youtube api key"), perm="knowledge.view",
          steps=("AI এজেন্ট → নলেজ বেস → ভিডিও লাইব্রেরি খুলুন", "চ্যানেল / প্লেলিস্ট / ভিডিওর লিংক দিয়ে “যোগ করুন”",
                 "পুরো চ্যানেল পেতে YouTube API কী বসান (knowledge.admin); দরকারে “AI সারাংশ” চালু করুন")),
    Place("ai_training", "AI এজেন্ট → AI-কে শেখানো → ট্রেন ডেটা", "/admin/agent-actions?tab=social&s=training",
          "AI-কে শেখানো সব কিছু এক ফাইলে ডাউনলোড, আর সেই ফাইল main server-এ আপলোড করে main database-এ বসানো",
          ("ট্রেন ডেটা", "train data", "training data", "ট্রেনিং ডেটা", "train data upload", "train data download",
           "ট্রেন ডেটা আপলোড", "ট্রেন ডেটা ডাউনলোড", "main database e push", "main server e train data"), super_only=True,
          steps=("এই অ্যাপে “ট্রেন ডেটা ডাউনলোড” চাপুন", "Main server-এর অ্যাপে একই পেজ খুলে ফাইলটি দিন",
                 "কী বদলাবে দেখে “নিশ্চিত করুন” চাপুন")),
    Place("ai_topic_docs", "AI এজেন্ট → AI-কে শেখানো → AI-এর টপিক ডকুমেন্ট", "/admin/agent-actions?tab=social&s=topics",
          "উত্তর-না-জানা বিষয়ে AI-এর লেখা বিস্তারিত ডকুমেন্ট; AI-এর ভূমিকা, চরিত্র ও সীমা সেট করা; রিভিউ",
          ("topic document", "টপিক ডকুমেন্ট", "topic database", "টপিক ডেটাবেস", "ai role", "AI-এর ভূমিকা", "ai character",
           "ai limit", "AI-এর সীমা", "নিষেধ বিষয়", "forbidden topic"), perm="knowledge.view",
          steps=("AI এজেন্ট → AI-কে শেখানো → AI-এর টপিক ডকুমেন্ট খুলুন", "ভূমিকা, চরিত্র, যে বিষয়ে লিখবে / লিখবে না সেট করে সংরক্ষণ",
                 "রিভিউ বাকি ডকুমেন্ট প্রকাশ / সম্পাদনা / বাতিল করুন")),
    Place("ai_reply_review", "AI এজেন্ট → অতিথিকে উত্তর → উত্তর যাচাই ও স্কোরকার্ড", "/admin/agent-actions?tab=social&s=review",
          "AI-এর আসল উত্তর পড়ে ঠিক / ভুল চিহ্ন দেওয়া (প্রথম ভুলের ধরন), আর স্কোরকার্ড: ঠিক উত্তরের হার, সবচেয়ে বেশি ভুল, স্টাফের হাতে যাওয়া",
          ("উত্তর যাচাই", "reply review", "review", "রিভিউ", "স্কোরকার্ড", "scorecard", "ঠিক উত্তরের হার", "pass rate",
           "AI কেমন করছে", "ai performance", "ভুল উত্তর", "wrong answer", "error analysis", "eval"), perm="social.view",
          steps=("AI এজেন্ট → অতিথিকে উত্তর → উত্তর যাচাই ও স্কোরকার্ড খুলুন", "যাচাই করুন: প্রতিটি উত্তরে “ঠিক আছে” বা “ভুল আছে” + প্রথম ভুলের ধরন",
                 "স্কোরকার্ড ট্যাবে সবচেয়ে বেশি যে ভুল হয় দেখুন")),
    Place("ai_built_knowledge", "AI এজেন্ট → AI-কে শেখানো → AI-এর বানানো নলেজ", "/admin/agent-actions?tab=social&s=built",
          "নতুন / বারবার আসা প্রশ্ন থেকে AI-এর বানানো নলেজ: দেখা, সম্পাদনা, অনুমোদন বা বাতিল",
          ("ai built knowledge", "ai-er banano", "AI-এর বানানো", "নলেজ রিভিউ", "knowledge review", "ai draft", "খসড়া নলেজ",
           "নতুন টপিক", "new topic", "বারবার প্রশ্ন", "repeat question"), perm="knowledge.view",
          steps=("AI এজেন্ট → AI-কে শেখানো → AI-এর বানানো নলেজ খুলুন", "রিভিউ বাকি তালিকায় AI-এর উত্তর ও প্রমাণ দেখুন",
                 "অনুমোদন / সম্পাদনা করে অনুমোদন / বাতিল চাপুন")),
    Place("hermes", "AI এজেন্ট → Hermes এজেন্ট", "/admin/agent-actions?tab=hermes",
          "নতুন Hermes AI এজেন্ট: কে অতিথিকে উত্তর দেবে (পুরনো / draft / স্বয়ংক্রিয়), জরুরি বোতাম, দৈনিক রিপোর্ট, বিশ্লেষণ",
          ("hermes", "হার্মিস", "নতুন এজেন্ট", "new agent", "agent mode", "এজেন্ট মোড", "পুরনো এজেন্টে ফিরুন", "daily report email", "দৈনিক রিপোর্ট ইমেইল"),
          super_only=True,
          steps=("AI এজেন্ট → AI সহকারী → Hermes এজেন্ট খুলুন", "সংযোগ: টোকেন root .env.config-এ দিন, Hermes API key দিন",
                 "মোড: আগে 'শুধু draft' দিয়ে দেখুন, Draft ও উত্তরে ভালো / ভালো না দিন", "সমস্যা হলে ওপরের লাল 'জরুরি: পুরনো agent-এ ফিরুন'")),
    Place("hermes_analysis", "চ্যাট → Hermes", "/admin/chat?with=hermes",
          "Hermes-কে চ্যাটে প্রশ্ন: রেজিস্ট্রেশনের তালিকা ও প্রোগ্রাম অনুযায়ী হিসাব (নিজের অধিকারের ডেটা), / দিয়ে কমান্ড",
          ("hermes বিশ্লেষণ", "hermes analysis", "hermes chat", "চ্যাটে hermes", "রেজিস্ট্রেশনের তালিকা", "registration list",
           "কতজন রেজিস্ট্রেশন", "/report", "/test"), perm="ai_analysis.use"),
    Place("roles", "Permission", "/admin/roles", "Role তৈরি ও কোন role কী করতে পারবে", ("permission", "permissions", "role", "roles", "পারমিশন", "অনুমতি", "রোল"), super_only=True),
    Place("roles_ai", "অনুমতি → AI অ্যাক্সেস", "/admin/roles?tab=ai",
          "রোল অনুযায়ী ও ইউজার অনুযায়ী AI চ্যাট এজেন্টের অ্যাক্সেস (ডেটা পড়া, যোগ / এডিট, মেসেজ, ফর্ম, শেখানো, Hermes, ওয়েব, ফাইল)",
          ("ai access", "এআই অ্যাক্সেস", "ai permission", "এআই অনুমতি", "ai er access", "ai অ্যাক্সেস", "role wise ai",
           "user wise ai", "ইউজার অনুযায়ী ai", "ai ke ki ki", "ai chat er access"), super_only=True,
          steps=("অনুমতি পেজ খুলুন", "রোলের জন্য: 'AI অ্যাক্সেস (রোল অনুযায়ী)' ট্যাব → রোল বাছুন → টিক দিন / তুলুন",
                 "একজনের জন্য: 'AI অ্যাক্সেস (ইউজার অনুযায়ী)' → ইউজার খুঁজুন → চালু / বন্ধ / রোল অনুযায়ী")),
    Place("performance", "Performance", "/admin/performance", "Communicator-দের performance, leaderboard, target", ("performance", "পারফরম্যান্স", "leaderboard", "লিডারবোর্ড", "target", "টার্গেট", "point", "পয়েন্ট"), perm="performance.view"),
    Place("my_performance", "My Performance", "/admin/my-performance", "নিজের performance", ("my performance", "আমার পারফরম্যান্স"), perm="performance.own"),
    Place("settings", "Settings", "/admin/settings", "সব setting-এর তালিকা", ("setting", "settings", "সেটিং", "সেটিংস", "কনফিগ", "config"), perm="settings.view"),
    # ── settings sections ──
    Place("agent_tasks", "AI Agent Tasks & Approval", "/admin/agent-actions", "AI Agent-এর কাজ (guest-দের email, reminder), approval queue ও report",
          ("agent task", "ai agent", "approval", "approve", "এজেন্ট", "অনুমোদন", "email report", "bulk email", "workflow"), perm="workflows.run", area="page",
          steps=("চ্যাটে লিখুন, যেমন “Orientation 2026-এর paid guest-দের congrats email পাঠাও”", "Agent প্রাপক বের করবে — email-এর subject/body লিখুন বা “AI দিয়ে লিখুন” চাপুন",
                 "Preview দেখে approval-এ পাঠান; reviewer Approve করলে পাঠানো শুরু হবে", "AI Agent Tasks পাতায় কে পেল / কে পেল না দেখুন")),
    Place("set_reminders", "Settings → রিমাইন্ডার ও অটোমেশন", "/admin/settings?open=reminders",
          "Hermes-এর reminder, একবার / প্রতিদিন / সাপ্তাহিক schedule, event condition, internal notification / task / chat action",
          ("reminder automation", "cron reminder", "রিমাইন্ডার", "অটোমেশন", "রিমাইন্ডার কীভাবে সেট করব",
           "reminder kivabe set korbo", "প্রতিদিন মনে করাও", "সাপ্তাহিক reminder", "condition trigger",
           "task complete হলে", "করণীয় সম্পন্ন হলে"), area="settings"),
    Place("set_docs", "Settings → সফটওয়্যার ডকুমেন্টেশন", "/admin/settings?open=docs",
          "পুরো সফটওয়্যারের গাইড — কোথায় কী আছে, কোন feature কীভাবে কাজ করে, কী করতে কী লাগবে",
          ("documentation", "docs", "ডকুমেন্টেশন", "ডকুমেন্ট", "গাইড", "guide", "manual", "ম্যানুয়াল", "help", "হেল্প", "সাহায্য"),
          area="settings"),
    Place("doc_security", "সফটওয়্যার ডকুমেন্টেশন → নিরাপত্তা", "/admin/settings?open=docs&doc=03-security",
          "পাসওয়ার্ড ও লগইনের নিয়ম, কে কী দেখেন, তথ্য কীভাবে রক্ষা হয়, অ্যাকাউন্ট বা কী ফাঁস হলে কী করবেন",
          ("security", "security guide", "সিকিউরিটি", "নিরাপত্তা", "nirapotta", "account hack", "অ্যাকাউন্ট হ্যাক", "phone hariye", "ফোন হারালে",
           "key leak", "কী ফাঁস"), area="settings"),
    Place("doc_privacy", "সফটওয়্যার ডকুমেন্টেশন → গোপনীয়তা ও অতিথির তথ্য", "/admin/settings?open=docs&doc=04-privacy",
          "অতিথির কোন তথ্য থাকে, AI ও বাইরের সেবায় কী যায়, কতদিন থাকে, মোছার অনুরোধ এলে কী করবেন",
          ("privacy", "privacy policy", "প্রাইভেসি", "গোপনীয়তা", "goponiyota", "data deletion", "ব্যক্তিগত তথ্য", "তথ্য মোছার অনুরোধ",
           "tothyo mochar onurodh"), area="settings"),
    Place("set_account", "Settings → My Account & Profile", "/admin/settings?open=password", "নিজের নাম, ছবি, password পরিবর্তন",
          ("password", "পাসওয়ার্ড", "profile photo", "প্রোফাইল ছবি", "my account", "আমার অ্যাকাউন্ট", "নাম পরিবর্তন", "ছবি পরিবর্তন"), perm="settings.view", area="settings"),
    Place("set_login", "Settings → Login Page Image", "/admin/settings?open=login-appearance", "Login পেজের ছবি ও লেখা", ("login image", "login page", "লগইন পেজ", "লগইন ছবি"), super_only=True, area="settings"),
    Place("set_pbx", "Settings → SIP নম্বর তালিকা → PBX সার্ভার সেটআপ", "/admin/settings?open=sip-numbers#pbx-server",
          "নিজস্ব Asterisk PBX: ক্যারিয়ার (IPTSP), ক্লিক করে কল, বিদেশি ও ইনকামিং কল, এক্সটেনশন, কলের সীমা, অফিস সময়ের বাইরে, ছুটিতে ও কল না ধরলে অটো ভয়েস ও বার্তা, PBX যুক্ত কি না",
          ("pbx server", "pbx সার্ভার", "pbx gui", "pbx setting", "asterisk", "অ্যাস্টেরিস্ক", "carrier", "ক্যারিয়ার",
           "click to call", "click and call", "ক্লিক করে কল", "sync token", "pbx token", "pbx maintain",
           "অফিস সময়ের বাইরে", "office time er baire", "office hours", "অটো ভয়েস", "auto voice", "voicemail", "ভয়েসমেইল",
           "call na dhorle voice", "busy voice", "ব্যস্ত হলে ভয়েস", "holiday voice", "ছুটির দিনের ভয়েস", "bises diner voice",
           "pbx setup", "public ip", "পাবলিক আইপি", "incoming call", "ইনকামিং কল", "foreign call", "বিদেশি কল"),
          perm="calls.manage_providers", area="settings",
          steps=("সেটিংস → SIP নম্বর তালিকা খুলুন, উপরে 'PBX সার্ভার সেটআপ' ট্যাব",
                 "'এই সফটওয়্যারের সাথে একই সার্ভারে' রেখে ক্যারিয়ার (ও চাইলে পাবলিক IP, বিদেশি / ইনকামিং কল) দিয়ে সংরক্ষণ করুন",
                 "'এই PBX-কে SIP ট্রাঙ্ক বানান' চাপুন, ইউজারদের এক্সটেনশন দিন",
                 "অটো ভয়েস (অফিস সময়ের বাইরে / ছুটির তারিখে / কেউ না ধরলে): ক্যারিয়ার সেটিংয়ের নিচে ভয়েস আপলোড, কোনটি কখন, অফিসের দিন-সময়, বার্তা কার কাছে যাবে দিয়ে চালু করুন",
                 "PBX সফটওয়্যারের সাথে নিজে চালু ও যুক্ত হয় — অবস্থায় 'যুক্ত' দেখুন")),
    Place("set_my_ai_key", "Settings → আমার AI কী", "/admin/settings?open=my-ai-key",
          "নিজের AI চ্যাট নিজের API কী দিয়ে, বা সুপার এডমিনের দেওয়া কী দিয়ে চালানো",
          ("amar ai key", "nijer ai key", "nijer api key", "nijer ai api key", "own api key", "my ai key", "my api key", "আমার ai কী", "নিজের ai কী", "নিজের api কী", "নিজের এপিআই কী"),
          area="settings",
          steps=("সেটিংস → আমার AI কী খুলুন", "'আমার নিজের কী' বা 'সুপার এডমিনের দেওয়া কী' বাছুন",
                 "নিজের কী হলে কোম্পানি, API কী ও মডেল দিন", "সংরক্ষণ চাপুন — কী নিজে পরীক্ষা হয়")),
    Place("set_my_sip", "Settings → আমার SIP নম্বর (রিংটোন, কল ফরওয়ার্ড)", "/admin/settings?open=my-sip",
          "নিজের এক্সটেনশন দেখা, এই ব্রাউজারে ইনকামিং কল গ্রহণ চালু / বন্ধ, কলের রিংটোন বদলানো বা নিজের রিংটোন দেওয়া, কল অন্য নম্বরে ফরওয়ার্ড করা",
          ("call forward", "call forword", "কল ফরওয়ার্ড", "call divert", "ringtone", "ring tone", "rington", "রিংটোন", "রিং টোন", "call sound", "কলের শব্দ", "আমার sip নম্বর", "amar sip number", "my sip"),
          perm="calls.make", area="settings",
          steps=("সেটিংস → আমার SIP নম্বর খুলুন", "'কলের রিংটোন' থেকে একটি বাছুন (বেজে শোনায়, নিজে সেট হয়)",
                 "নিজের গান / সুর চাইলে 'নিজের রিংটোন দিন' চেপে ফাইল দিন",
                 "কল ফরওয়ার্ড: 'ব্যস্ত বা না ধরলে' বা 'সব কল' বেছে নম্বর দিয়ে সংরক্ষণ করুন")),
    Place("set_call", "Settings → Direct Call (SIP)", "/admin/settings?open=call", "SIP provider, WSS address, প্রত্যেক communicator-এর extension",
          ("sip", "call", "কল", "direct call", "ডাইরেক্ট কল", "phone call", "ফোন কল", "extension", "এক্সটেনশন", "pbx", "iptsp", "softphone", "zoiper"),
          admin_only=True, area="settings",
          steps=("Settings → Direct Call (SIP) খুলুন", "“+ SIP Provider” চাপুন", "Provider-এর WSS address (wss://…) ও SIP domain দিন",
                 "প্রত্যেক communicator-এর extension ও password দিন (বা shared account)", "Default বেছে নিন — সব কিছু নিজে save হয়",
                 "Task বা Guest পেজে Call চাপলে software নিজেই call করবে (HTTPS ও microphone permission লাগবে)")),
    Place("set_email", "Settings → Email Configuration", "/admin/settings?open=email", "SMTP host, port, user, password; test email",
          ("email", "ইমেইল", "smtp", "mail", "মেইল"), admin_only=True, area="settings"),
    Place("set_payment", "Settings → Payment Gateway (SSLCommerz)", "/admin/settings?open=payment", "SSLCommerz Store ID/Password, sandbox/live, return URL",
          ("payment", "পেমেন্ট", "sslcommerz", "bkash", "বিকাশ", "nagad", "নগদ", "gateway", "গেটওয়ে", "store id"), admin_only=True, area="settings",
          steps=("Settings → Payment Gateway খুলুন", "SSLCommerz Store ID ও Password দিন", "Sandbox mode true/false ঠিক করুন",
                 "Event-এর Settings tab-এ Enable Payment চালু করে amount দিন")),
    Place("set_ai", "Settings → AI মডেল ও API কী → AI কোন ডেটা ব্যবহার করবে", "/admin/settings?open=ai-model", "AI কোন data দেখতে পারবে (অতিথি, করণীয়, রিপোর্ট, রেজিস্ট্রেশন)", ("ai setup", "ai setting", "এআই সেটিং", "ai access", "ai permission"), admin_only=True, area="settings"),
    Place("set_social", "Settings → সোশ্যাল প্ল্যাটফর্ম সংযোগ", "/admin/settings?open=social", "Facebook Page, Instagram, WhatsApp নম্বর যুক্ত করা; Meta token, verify token, app secret, webhook", ("social setup", "facebook connect", "facebook login", "facebook diye page connect", "ফেসবুক দিয়ে সংযোগ", "messenger token", "whatsapp token", "webhook", "ওয়েবহুক", "page token", "page connect", "পেজ সংযোগ", "সোশ্যাল সংযোগ", "নম্বর সংযোগ", "telegram", "টেলিগ্রাম", "telegram bot", "chat id"), perm="social.setup", area="settings"),
    Place("set_ai_model", "Settings → AI মডেল ও API কী", "/admin/settings?open=ai-model", "Claude / ChatGPT / Gemini API কী, প্রধান / ব্যাকআপ, AI চ্যাট কে ব্যবহার করবে", ("ai model", "এআই মডেল", "api key", "এপিআই কী", "ai key", "chatgpt key", "claude key", "gemini key", "মডেল বদল"), perm="ai.setup", area="settings"),
    Place("set_task_models", "Settings → AI মডেল ও API কী → কোন কাজে কোন মডেল", "/admin/settings?open=ai-model#task-models",
          "প্রতিটি কাজের (অতিথিকে উত্তর, কমেন্ট, AI চ্যাট, ট্রেইনার, কলের সারাংশ …) জন্য আলাদা AI মডেল বাছা; খালি = প্রধান AI",
          ("kon kaje kon model", "কোন কাজে কোন মডেল", "task model", "model per task", "কাজ অনুযায়ী মডেল", "alada model",
           "আলাদা মডেল"), perm="ai.setup", area="settings",
          steps=("সেটিংস → AI মডেল ও API কী খুলুন", "'কোন কাজে কোন মডেল' অংশে কাজের পাশের তালিকা থেকে মডেল বাছুন (খালি = প্রধান AI)",
                 "সেভ করুন চাপুন — পরের AI কল থেকেই চলবে")),
    Place("set_resource", "Settings → Resource ব্যবহার", "/admin/settings?open=resource-usage",
          "storage ও CPU: মোট, প্রতিটি feature ও কাজের", ("resource usage", "রিসোর্স", "storage", "cpu"), super_only=True, area="settings"),
    Place("set_token_usage", "Settings → Resource ব্যবহার → টোকেন ব্যবহার", "/admin/settings?open=resource-usage&tab=tokens",
          "কোন ইউজার কোন AI মডেল কখন কত টোকেন ব্যবহার করেছেন — লাইন গ্রাফ (জুম: আজ / ৩০ দিন / ১২ মাস / সব বছর)",
          ("ai usage", "ai ব্যবহার", "token usage", "token", "টোকেন", "কে কত ai",
           "model usage", "মডেলের ব্যবহার", "ai khoroch", "এআই খরচ"), super_only=True, area="settings"),
    Place("set_compression", "Settings → ডেটা কমপ্রেশন", "/admin/settings?open=data-compression",
          "চ্যাটের লেখা, পুরোনো ফাইল ও বড় ছবি কমপ্রেস করে জায়গা বাঁচানো; পুরোনো অতিথি-চ্যাট সারাংশ করা (অটো কমপ্যাক্ট)",
          ("compress", "compression", "কমপ্রেস", "কমপ্রেশন", "storage bachano", "জায়গা বাঁচানো", "file choto", "ফাইল ছোট",
           "chobi choto", "ছবি ছোট", "zip", "compact", "auto compact", "কমপ্যাক্ট", "purono chat", "পুরোনো চ্যাট", "chat summary",
           "চ্যাট সারাংশ"), super_only=True, area="settings"),
    Place("set_super", "Settings → Super Admins", "/admin/settings?open=super-admins", "একাধিক Super Admin / handover", ("super admin", "সুপার এডমিন", "সুপার এডমিন", "handover"), super_only=True, area="settings"),
    Place("set_claude", "Settings → External Database Access → Claude AI সংযোগ", "/admin/settings?open=claude",
          "Claude Desktop বা Claude Code-কে নিজের অ্যাকাউন্টে যুক্ত করা; Claude দিয়ে সহকারী ও Social Agent-কে শেখানো, পরীক্ষা করা",
          ("claude connect", "claude desktop", "claude code", "claude chat", "ক্লড", "claude সংযোগ", "claude diye ai shekhano",
           "claude diye assistant update", "claude mcp"), perm="claude.connect", area="settings",
          steps=("Settings → External Database Access → Claude AI সংযোগ খুলুন", "নাম দিয়ে 'সংযোগ তৈরি করুন' চাপুন (শেখাতে হলে 'পরিবর্তনও করতে পারবে' টিক দিন)",
                 "Claude Desktop-এর কনফিগ, অথবা Claude Code-এর কমান্ড কপি করে চালান")),
    Place("set_partner", "Settings → Partner API & MCP", "/admin/settings?open=partner-api", "Partner-দের API key ও MCP access", ("api key", "partner", "পার্টনার", "mcp", "api"), perm="api_keys.manage", area="settings"),
    Place("set_stages", "Settings → অতিথির স্টেজ", "/admin/settings?open=guest-stages", "অতিথির স্টেজ তালিকা যোগ / সরানো / ক্রম (শুধু এডমিন)",
          ("stage list", "স্টেজ তালিকা", "guest stage", "অতিথির স্টেজ", "স্টেজ যোগ"), perm="tasks.assign", area="settings"),
    Place("set_sheets", "Settings → Google Sheets", "/admin/settings?open=google-sheets", "AI এজেন্টের Google Sheet পড়া / তৈরি / সম্পাদনার সংযোগ (service account)",
          ("google sheet", "গুগল শিট", "service account", "sheet সংযোগ", "spreadsheet setup"), admin_only=True, area="settings"),
    Place("report_fields", "Reports → রিপোর্ট ফর্মের ঘর", "/admin/reports", "দৈনিক রিপোর্ট ফর্মে নতুন ঘর যোগ করা",
          ("report field", "রিপোর্টের ঘর", "রিপোর্ট ফর্ম", "report form"), perm="reports.feedback"),
    Place("set_temp", "Settings → Temporary Data Access", "/admin/settings?open=temp-access", "নির্দিষ্ট সময়ের জন্য অন্য group/main database access", ("temporary access", "temp access", "অস্থায়ী অ্যাক্সেস", "টেম্পোরারি অ্যাক্সেস", "data access"), super_only=True, area="settings"),
]

NAV_WORDS = ("নিয়ে যাও", "নিয়ে যান", "নিয়ে চলো", "যাও", "যান", "খোলো", "খুলো", "খুলে দাও", "খুলুন", "ওপেন", "open", "go to", "goto",
             "take me", "navigate", "redirect", "দেখিয়ে দাও", "দেখিয়ে দিন", "পেজে যাও", "page e jao", "niye jao", "kholo")
HELP_WORDS = ("কোথায়", "কোথায়", "কই", "where", "কিভাবে", "কীভাবে", "কি ভাবে", "how to", "how do", "how can", "setup", "set up", "সেটআপ",
              "সেট করব", "সেট করবো", "কনফিগার", "configure", "কোন পেজ", "which page", "কোন সেটিং", "কোন setting", "ধাপ", "steps", "guide", "গাইড")


def _allowed(place: Place, user: models.User, perms: set[str]) -> bool:
    if place.super_only:
        return bool(user.is_super_admin)
    if place.admin_only and not (user.is_super_admin or user.role == "admin"):
        return False
    if place.perm and not user.is_super_admin and place.perm not in perms:
        # a few pages open with either of two permissions
        if place.key == "events" and "events.create" in perms:
            return True
        if place.key == "groups" and "user_list.view" in perms:
            return True
        if place.key == "users" and "users.create" in perms:
            return True
        return False
    return True


def _hits(text: str, words: tuple[str, ...]) -> int:
    n = 0
    for w in words:
        if re.fullmatch(r"[a-z0-9 .\-]+", w):
            if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text):
                n += 2 if " " in w else 1
        elif w in text:
            n += 2 if len(w) > 4 else 1
    return n


@dataclass
class Resolution:
    wants_nav: bool = False
    wants_help: bool = False
    places: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_app_question(self) -> bool:
        return (self.wants_nav or self.wants_help) and bool(self.places)


def _link(title: str, route: str, desc: str, steps: tuple[str, ...] = (), kind: str = "page") -> dict[str, Any]:
    return {"type": "navigate", "label": title, "to": route, "desc": desc, "steps": list(steps), "kind": kind}


def _entity_links(db: Session, user: models.User, text: str, perms: set[str]) -> list[dict[str, Any]]:
    """Deep links to a specific event / event tab / sheet / group / guest."""
    out: list[dict[str, Any]] = []
    # events by name (only visible ones)
    if user.is_super_admin or perms & {"events.view", "events.create", "sheets.view"}:
        q = permissions.scope_projects(db.query(models.Project), db, user).order_by(models.Project.created_at.desc()).limit(500)
        projects = q.all()

        def mentioned(name: str) -> bool:
            name = (name or "").strip().lower()
            # whole-name match with word boundaries: "load event 1" must not match "load event 12"
            return bool(name) and re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text) is not None

        exact = [p for p in projects if mentioned(p.name) or mentioned(f"{p.title_part1} {p.title_part2}")]
        # longest names first ("Orientation 2026 Dhaka" beats "Orientation")
        exact.sort(key=lambda p: -len(p.name or ""))
        for p in exact[:2]:
            if _has_any(text, ("sheet", "শিট", "excel")) and (user.is_super_admin or "sheets.view" in perms):
                out.append(_link(f"{p.name} — Sheet", f"/admin/sheets/{p.id}", "এই event-এর registration sheet", kind="event"))
            tab = ("registrations" if _has_any(text, ("registration", "রেজিস্ট্রেশন", "নিবন্ধন")) else
                   "settings" if _has_any(text, ("setting", "সেটিং", "payment", "পেমেন্ট", "email", "ইমেইল", "visibility")) else
                   "fields" if _has_any(text, ("field", "ফিল্ড", "form", "ফর্ম", "প্রশ্ন")) else "event")
            if user.is_super_admin or perms & {"events.view", "events.create"}:
                out.append(_link(f"{p.name} — {tab.title()}", f"/admin/projects/{p.id}?tab={tab}", "এই event-এর পেজ", kind="event"))
    # groups by name
    if user.is_super_admin or perms & {"groups.view", "user_list.view"}:
        for g in db.query(models.Group).filter(models.Group.is_active.is_(True)).limit(200).all():
            if g.name and g.name.lower() in text:
                out.append(_link(f"Group — {g.name}", f"/admin/groups/{g.id}", "Group details, member, admin", kind="group"))
    # a guest by phone number / registration ID (index look-ups, safe at any size)
    if user.is_super_admin or "guests.view" in perms:
        from ..routers.guests import customer_search_filter

        ascii_text = text.translate(BN_DIGITS)
        phones = re.findall(r"(?:\+?88)?01\d{9}", ascii_text)
        regs = re.findall(r"qf-?[0-9a-z]{8,10}", ascii_text)
        for term in phones[:2] + [r.upper() for r in regs[:2]]:
            cq = db.query(models.Customer).filter(customer_search_filter(db, term))
            from .. import permissions as _perms
            _scope = _perms.customer_scope_clause(db, user) if user is not None else None
            if _scope is not None:
                cq = cq.filter(_scope)
            c = cq.limit(1).first()
            if c is not None:
                out.append(_link(f"Guest — {c.full_name or c.mobile}", f"/admin/customers/{c.id}", "Guest profile, history, call log", kind="guest"))
    return out


def _has_any(text: str, words: tuple[str, ...]) -> bool:
    return _hits(text, words) > 0


def resolve(db: Session, user: models.User, message: str) -> Resolution:
    text = (message or "").lower().translate(BN_DIGITS)
    perms = permissions.get_effective_permissions(db, user)
    res = Resolution(wants_nav=_has_any(text, NAV_WORDS), wants_help=_has_any(text, HELP_WORDS))
    scored = []
    for place in PLACES:
        score = _hits(text, place.keywords)
        if score and _allowed(place, user, perms):
            # a settings word + a settings section → prefer the section
            if place.area == "settings" and _has_any(text, ("setting", "সেটিং", "setup", "সেটআপ", "configure", "কনফিগ")):
                score += 2
            scored.append((score, place))
    scored.sort(key=lambda sp: -sp[0])
    entity = _entity_links(db, user, text, perms)
    res.places = entity + [_link(p.title, p.route, p.desc, p.steps, p.area) for _, p in scored[:4]]
    # de-duplicate by route
    seen, uniq = set(), []
    for item in res.places:
        if item["to"] not in seen:
            seen.add(item["to"])
            uniq.append(item)
    res.places = uniq[:5]
    return res


def catalog_for(user: models.User, db: Session) -> list[dict[str, str]]:
    """Every place this user may open (for "what can I do here?")."""
    perms = permissions.get_effective_permissions(db, user)
    return [{"title": p.title, "route": p.route, "desc": p.desc} for p in PLACES if _allowed(p, user, perms)]


def answer_text(res: Resolution) -> str:
    """Grounded, template answer (works without an AI key)."""
    if not res.places:
        return ""
    top = res.places[0]
    lines = []
    if res.wants_nav:
        lines.append(f"{top['label']} খোলা হচ্ছে।")
    else:
        lines.append(f"{top['label']} — {top['desc']}।")
    if top.get("steps") and (res.wants_help or not res.wants_nav):
        lines.append("ধাপগুলো:")
        lines += [f"{i}. {s}" for i, s in enumerate(top["steps"], 1)]
    if len(res.places) > 1:
        lines.append("আরও দেখুন: " + ", ".join(p["label"] for p in res.places[1:]))
    return "\n".join(lines)
