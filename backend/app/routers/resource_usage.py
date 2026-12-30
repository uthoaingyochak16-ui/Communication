import logging
import os
import threading
import time
from pathlib import Path

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import models
from ..config import settings
from ..database import get_db, SessionLocal
from ..models import bd_now
from ..permissions import require_super_admin

router = APIRouter(
    prefix="/api/admin/resource-usage",
    tags=["resource usage"],
    dependencies=[Depends(require_super_admin)],
)
logger = logging.getLogger(__name__)
_cpu_sample_lock = threading.Lock()
_cpu_previous: tuple[float, float] | None = None
_cpu_latest: dict[str, float | bool | None] = {"percent": None, "capacity": None, "available": False}
_cpu_recipients_lock = threading.Lock()
_cpu_recipients: tuple[float, list[str]] = (0.0, [])

FEATURES = (
    ("users", "ইউজার অ্যাকাউন্ট"),
    ("guest_profiles", "অতিথির প্রোফাইল"),
    ("tasks", "করণীয় ও টাস্ক"),
    ("reports", "রিপোর্ট"),
    ("programs", "প্রোগ্রাম"),
    ("chat", "চ্যাট"),
    ("social", "সোশ্যাল ইনবক্স"),
    ("ai", "AI এজেন্ট"),
    ("other", "সিস্টেম ও অন্যান্য ডেটা"),
)

TABLE_FEATURES = {
    "users": {
        "users", "user_account_logs", "user_fields", "roles", "role_permissions",
        "groups", "group_members", "group_member_permissions", "project_member_permissions",
        "project_permissions", "push_subscriptions", "nav_seen", "access_grants",
    },
    "guest_profiles": {
        "customers", "customer_contacts", "customer_fields", "customer_family_links",
        "customer_groups", "customer_followups", "guest_program_entries",
    },
    "tasks": {
        "tasks", "call_logs", "call_records", "call_number_tags", "communication_logs",
        "customer_communications", "executive_sessions", "executive_activity_logs",
        "executive_targets",
    },
    "reports": {"reports", "report_feedbacks", "daily_reports", "admin_performance_feedback"},
    "programs": {
        "projects", "form_fields", "registrations", "payments", "archived_leads",
        "short_links", "project_link_clicks", "join_requests",
    },
    "chat": {
        "chat_conversations", "chat_messages", "group_messages", "group_message_reads",
        "broadcast_messages", "broadcast_message_reads",
    },
    "social": {
        "social_contacts", "social_channels", "social_messages", "social_guests", "social_leads",
        "social_posts", "social_post_comments", "social_post_replies",
    },
    "ai": {
        "social_qa", "social_ai_logs", "knowledge_changes", "knowledge_imports", "knowledge_sheets",
        "knowledge_sheet_rows", "knowledge_variables", "knowledge_saved_views", "social_knowledge_files",
        "ai_lessons", "ai_unanswered", "ai_embeddings", "ai_pending_actions", "ai_write_audit", "guest_requests",
        "program_waitlist", "agent_actions", "agent_audit_log", "agent_conversations", "agent_permissions",
        "agent_reminders", "workflow_templates", "workflow_runs", "workflow_run_recipients", "claude_connections",
    },
}

# what each part of the AI agent / Social Inbox keeps (Storage, broken down)
PARTS = {
    "ai": [
        ("knowledge", "নলেজ: প্রশ্নোত্তর", {"social_qa"}),
        ("knowledge_history", "নলেজের পরিবর্তনের ইতিহাস ও ইমপোর্ট", {"knowledge_changes", "knowledge_imports", "knowledge_saved_views"}),
        ("sheets", "শিট (যোগাযোগ, বই, লিংক, প্রোগ্রাম) ও ভেরিয়েবল", {"knowledge_sheets", "knowledge_sheet_rows", "knowledge_variables"}),
        ("files", "নলেজের ফাইল (PDF, Word…)", {"social_knowledge_files"}),
        ("logs", "AI-এর উত্তরের লগ", {"social_ai_logs"}),
        ("teaching", "শেখানো নির্দেশ / নিয়ম / স্কিল ও উত্তর-না-জানা প্রশ্ন", {"ai_lessons", "ai_unanswered"}),
        ("search_index", "অর্থ দিয়ে খোঁজার ইনডেক্স (embedding)", {"ai_embeddings"}),
        ("actions", "এজেন্টের কাজ: রেজিস্ট্রেশন, অনুরোধ, অপেক্ষার তালিকা, অডিট",
         {"ai_pending_actions", "ai_write_audit", "guest_requests", "program_waitlist"}),
        ("assistant", "AI চ্যাট, ওয়ার্কফ্লো ও Claude সংযোগ",
         {"agent_actions", "agent_audit_log", "agent_conversations", "agent_permissions", "agent_reminders",
          "workflow_templates", "workflow_runs", "workflow_run_recipients", "claude_connections"}),
    ],
    "social": [
        ("messages", "মেসেজ", {"social_messages"}),
        ("conversations", "কথোপকথন ও অতিথির প্রোফাইল", {"social_contacts", "social_guests"}),
        ("leads", "লিড", {"social_leads"}),
        ("posts", "পোস্ট ও কমেন্ট", {"social_posts", "social_post_comments", "social_post_replies"}),
        ("channels", "Page / নম্বর সংযোগ", {"social_channels"}),
        ("uploads", "ছবি ও ফাইল (অতিথির পাঠানো, প্রোফাইল ছবি)", set()),
    ],
}

# what each measured task is called on the page
TASK_LABELS = {
    "calls": "কল ম্যানেজমেন্ট (কল রেকর্ড, বিল, কর্মী ট্র্যাকিং)", "call-logs": "সফটফোন কল ও SIP নম্বর",
    "guest_reply": "অতিথিকে উত্তর দেওয়া (নলেজ খোঁজা, যাচাই)", "comment_agent": "কমেন্ট পড়া / উত্তর / লুকানো", "youtube_ai": "YouTube কমেন্টে AI উত্তর",
    "trainer_chat": "AI-কে নির্দেশ দিন (চ্যাট)", "test_chat": "AI পরীক্ষা চ্যাট", "try_change": "শেখানোর কার্ডের আগে / পরে পরীক্ষা", "semantic_search": "অর্থ দিয়ে খোঁজার সেটআপ",
    "semantic_index": "অর্থ দিয়ে খোঁজার ইনডেক্স তৈরি", "builtin_data": "বিল্ট-ইন ডেটা পাতা", "data_refresh": "ওয়েবসাইট থেকে ডেটা আপডেট",
    "ai_pages": "AI এজেন্টের পাতাগুলো", "reply_suggestions": "রিপ্লাই সাজেশন", "knowledge": "নলেজ বেস পাতা",
    "ai_chat": "AI চ্যাট (সহকারী)", "workflows": "ওয়ার্কফ্লো পাতা", "workflow_runs": "ওয়ার্কফ্লো চালানো", "omni": "Omni Agent",
    "hermes": "Hermes agent (মোড, মডেল প্রক্সি, টুল, দৈনিক রিপোর্ট)",
    "chat_compact": "পুরোনো চ্যাট সারাংশ করা",
    "knowledge_builder": "AI-এর নলেজ বানানো (নতুন / বারবার আসা প্রশ্ন)",
    "topic_docs": "AI-এর টপিক ডকুমেন্ট লেখা",
    "video_library": "ভিডিও লাইব্রেরি (লিংক থেকে ভিডিও আনা, সারাংশ)",
    "claude_connect": "Claude সংযোগ",
    "notify_lists": "জানানোর তালিকা (আপডেট খোঁজা, অতিথিকে জানানো)",
    "incoming_message": "নতুন মেসেজ গ্রহণ ও সংরক্ষণ", "webhook": "Meta webhook", "telegram_setup": "Telegram bot সংযোগ", "hermes_commands": "Hermes কমান্ড (Telegram / Messenger)", "comments": "কমেন্ট ট্যাব", "posts": "পোস্ট ট্যাব",
    "leads": "লিড", "guest_profiles": "অতিথির প্রোফাইল", "export": "চ্যাট ডাউনলোড", "inbox": "ইনবক্স (মেসেজ পড়া / পাঠানো)",
    "auto_reply": "অপেক্ষার পর স্বয়ংক্রিয় উত্তর", "comment_poll": "নতুন কমেন্ট খোঁজা", "post_sync": "পোস্ট আপডেট", "page_insights": "পেজ ইনসাইট", "reviews": "পেজ রিভিউ", "lead_ads": "Lead Ads থেকে লিড", "labels": "কথোপকথনের লেবেল",
    "chat_buttons": "চ্যাট শুরুর বাটন ও মেনু", "comment_filter": "কমেন্ট কী-ওয়ার্ড ফিল্টার",
    "system": "সিস্টেম (কোনো কাজ চলছিল না)", "email": "ইমেইল পাঠানো", "payment_followup": "পেমেন্ট যাচাই ও আসন ছাড়া", "reminders": "রিমাইন্ডার", "report_reminders": "দৈনিক রিপোর্টের রিমাইন্ডার", "optin": "অতিথির খবর জানানোর অনুমতি", "cleanup": "পুরোনো ডেটা পরিষ্কার", "activity_journal": "দৈনিক পরিবর্তন (সারাংশ ও আর্কাইভ)", "insights": "বিশ্লেষণ (ফানেল, লিড স্কোর, সাপ্তাহিক সারাংশ)", "insights_sla": "বিশ্লেষণ: অপেক্ষায় থাকা অতিথির অ্যালার্ট", "guest_progress": "বিশ্লেষণ: অগ্রগতির রিমাইন্ডার (পরামর্শ, পরের সেশন, NPS)", "data_compression": "ডেটা কমপ্রেশন (পুরোনো ফাইল ছোট করা)",
    "voice_message": "অতিথির ভয়েস মেসেজ শোনা (লেখায় রূপ)", "call_summary": "কল রেকর্ডিংয়ের AI সারাংশ", "call_live_text": "কল চলার সময় লাইভ লেখা",
    "files": "ফাইল দেখানো", "pages": "পাতা লোড", "program-sheets": "প্রোগ্রামের ধরন অনুযায়ী শিট",
}


def _read_container_cpu() -> tuple[float, float] | None:
    """Return cumulative container CPU seconds and allocated CPU cores."""
    cgroup = Path("/sys/fs/cgroup")
    stat_file = cgroup / "cpu.stat"
    if stat_file.is_file():
        stats = dict(
            line.split() for line in stat_file.read_text(encoding="ascii").splitlines()
            if len(line.split()) == 2
        )
        usage_usec = float(stats["usage_usec"])
        quota_text, period_text = (cgroup / "cpu.max").read_text(encoding="ascii").split()
        capacity = float(quota_text) / float(period_text) if quota_text != "max" else float(os.cpu_count() or 1)
        return usage_usec / 1_000_000, max(capacity, 0.01)

    for base in (cgroup / "cpu,cpuacct", cgroup / "cpu"):
        usage_file = base / "cpuacct.usage"
        quota_file = base / "cpu.cfs_quota_us"
        period_file = base / "cpu.cfs_period_us"
        if usage_file.is_file() and quota_file.is_file() and period_file.is_file():
            usage_seconds = float(usage_file.read_text(encoding="ascii").strip()) / 1_000_000_000
            quota = float(quota_file.read_text(encoding="ascii").strip())
            period = float(period_file.read_text(encoding="ascii").strip())
            capacity = quota / period if quota > 0 else float(os.cpu_count() or 1)
            return usage_seconds, max(capacity, 0.01)
    return None


def sample_container_cpu_usage() -> None:
    """Sample CPU utilization as a percentage of the backend container limit."""
    global _cpu_previous
    with _cpu_sample_lock:
        reading = _read_container_cpu()
        if reading is None:
            _cpu_latest.update({"percent": None, "capacity": None, "available": False})
            return

        usage_seconds, capacity = reading
        now = time.monotonic()
        previous = _cpu_previous
        _cpu_previous = (usage_seconds, now)
        _cpu_latest["available"] = True
        if previous is None:
            _cpu_latest["percent"] = None
        else:
            cpu_delta = max(0.0, usage_seconds - previous[0])
            elapsed = now - previous[1]
            _cpu_latest["percent"] = round(min(100.0, cpu_delta / elapsed / capacity * 100), 1) if elapsed > 0 else None
        _cpu_latest["capacity"] = round(capacity, 2)


def container_cpu_usage() -> dict[str, float | bool | None]:
    with _cpu_sample_lock:
        return dict(_cpu_latest)


def _super_admin_recipients() -> list[str]:
    global _cpu_recipients
    now = time.monotonic()
    with _cpu_recipients_lock:
        cached_at, recipients = _cpu_recipients
        if now - cached_at < 30:
            return recipients
        try:
            with SessionLocal() as db:
                recipients = [
                    str(user_id)
                    for (user_id,) in db.query(models.User.id).filter(
                        models.User.is_super_admin.is_(True),
                        models.User.is_active.is_(True),
                    ).all()
                ]
        except Exception:
            logger.exception("Could not find Super Admins for live CPU metrics")
            return []
        _cpu_recipients = (now, recipients)
        return recipients


def publish_container_cpu_usage() -> None:
    sample_container_cpu_usage()
    usage = container_cpu_usage()
    if not usage["available"]:
        return
    recipients = _super_admin_recipients()
    if not recipients:
        return
    from ..realtime import broker, utc_iso

    broker.publish_from_sync({
        "type": "cpu_usage",
        **usage,
        "target_user_ids": recipients,
        "timestamp": utc_iso(),
    })


def _directory_sizes(directory: str) -> tuple[int, dict[str, int]]:
    root = Path(directory)
    by_feature = {feature: 0 for feature, _ in FEATURES}
    total = 0
    if not root.exists():
        return total, by_feature
    try:
        project_ids = set()
        with SessionLocal() as db:
            project_ids = set(db.execute(select(models.Project.id)).scalars())
    except Exception:
        logger.exception("Could not load program IDs for upload storage attribution")

    try:
        for path in root.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                size = path.stat().st_size
            except OSError:
                logger.warning("Could not read upload file size: %s", path)
                continue
            total += size
            name = path.name
            if name.startswith("chat_"):
                feature = "chat"
            elif name.startswith("profile_"):
                feature = "users"
            elif name.startswith("customer_"):
                feature = "guest_profiles"
            elif name.startswith("social-"):
                feature = "social"  # what guests sent, their profile pictures
            elif any(name.startswith(f"{project_id}-") for project_id in project_ids):
                feature = "programs"
            else:
                feature = "other"
            by_feature[feature] += size
    except OSError:
        logger.exception("Could not scan upload storage directory %s", root)
    return total, by_feature


def _call_recording_size(directory: str) -> int:
    root = Path(directory)
    if not root.exists():
        return 0
    total = 0
    try:
        for path in root.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                total += path.stat().st_size
            except OSError:
                logger.warning("Could not read call recording size: %s", path)
    except OSError:
        logger.exception("Could not scan call recording directory %s", root)
    return total


def _table_sizes(db: Session) -> dict[str, int]:
    rows = db.execute(text(
        "SELECT c.relname, pg_total_relation_size(c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname IN ('public', 'ai', 'chat') AND c.relkind IN ('r', 'm')")).all()
    return {name: int(size) for name, size in rows}


def _parts(table_sizes: dict[str, int], uploads: dict[str, int]) -> dict[str, list[dict]]:
    out = {}
    for feature, parts in PARTS.items():
        items = []
        for key, label, tables in parts:
            size = sum(table_sizes.get(t, 0) for t in tables)
            if key == "uploads":
                size += uploads.get(feature, 0)
            items.append({"key": key, "label": label, "storage_bytes": size})
        out[feature] = sorted(items, key=lambda x: -x["storage_bytes"])
    return out


def _cpu_report(db: Session, days: int) -> dict:
    """CPU per feature and task over the last `days` days (today included), from feature_cpu_usage."""
    since = (bd_now().date() - timedelta(days=days - 1)).isoformat()
    labels = dict(FEATURES)
    features: dict[str, dict] = {}
    for row in db.query(models.FeatureCpuUsage).all():
        parts = (row.feature or "").split("|")
        if len(parts) != 3 or parts[0] < since:
            continue  # older than the period (or an old-style row)
        _day, feature, task = parts
        feature = feature if feature in labels else "other"
        item = features.setdefault(feature, {"key": feature, "label": labels[feature], "cpu_seconds": 0.0, "calls": 0, "tasks": {}})
        item["cpu_seconds"] += float(row.cpu_seconds or 0)
        item["calls"] += int(row.request_count or 0)
        t = item["tasks"].setdefault(task, {"key": task, "label": TASK_LABELS.get(task, task), "cpu_seconds": 0.0, "calls": 0})
        t["cpu_seconds"] += float(row.cpu_seconds or 0)
        t["calls"] += int(row.request_count or 0)
    out = []
    for item in features.values():
        item["tasks"] = sorted(item["tasks"].values(), key=lambda t: -t["cpu_seconds"])
        out.append(item)
    out.sort(key=lambda x: -x["cpu_seconds"])
    first = db.query(models.FeatureCpuUsage.feature).filter(models.FeatureCpuUsage.feature.like("____-__-__|%")) \
        .order_by(models.FeatureCpuUsage.feature).first()
    return {"days": days, "since": since, "total_seconds": sum(x["cpu_seconds"] for x in out), "by_feature": out,
            "measuring_since": first[0][:10] if first else None}


def _ai_model_usage(db: Session, days: int) -> dict:
    """The AI model's own work (it runs on the provider's servers, not our CPU): replies and tokens in the period."""
    from datetime import datetime, time as dtime

    start = datetime.combine(bd_now().date() - timedelta(days=days - 1), dtime.min)
    calls = replies = tokens_in = tokens_out = cached = 0
    for (usage,) in db.query(models.SocialAiLog.usage).filter(models.SocialAiLog.created_at >= start).yield_per(500):
        replies += 1
        if isinstance(usage, dict):
            calls += int(usage.get("calls") or 0)
            tokens_in += int(usage.get("input") or 0)
            tokens_out += int(usage.get("output") or 0)
            cached += int(usage.get("cache_read") or 0)
    return {"replies": replies, "model_calls": calls, "input_tokens": tokens_in, "output_tokens": tokens_out,
            "cached_tokens": cached}


def _database_storage(db: Session) -> tuple[int, dict[str, int]]:
    if db.bind.dialect.name != "postgresql":
        raise RuntimeError("Feature-wise database storage reporting requires PostgreSQL")
    database_bytes = db.execute(
        text("SELECT pg_database_size(current_database())")
    ).scalar_one()
    rows = db.execute(
        text(
            "SELECT c.relname, pg_total_relation_size(c.oid) "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname IN ('public', 'ai', 'chat') AND c.relkind IN ('r', 'm')"
        )
    ).all()
    by_feature = {feature: 0 for feature, _ in FEATURES}
    table_total = 0
    table_features = {
        table: feature for feature, tables in TABLE_FEATURES.items() for table in tables
    }
    for table_name, size in rows:
        size = int(size)
        table_total += size
        by_feature[table_features.get(table_name, "other")] += size
    by_feature["other"] += max(0, int(database_bytes) - table_total)
    return int(database_bytes), by_feature


@router.get("/ai-models")
def ai_model_usage(
    days: int = Query(7, ge=1, le=90),
    user_id: str = Query("", max_length=40),
    model: str = Query("", max_length=120),
    scale: str = Query("", pattern="^(|hour|day|month|year)$"),
    db: Session = Depends(get_db),
    _super_admin: models.User = Depends(require_super_admin),
):
    """Who used which AI model, how much, when (ai_usage.py; user, 20 Dec 2026). Graph-ready: a time series split by
    model and by person, plus the totals per person and per model. `user_id` / `model` narrow everything down
    (user_id "system" = guest replies / jobs).

    `scale` = the graph's zoom (user: "zoom in er madhome today ... zoom out korte korte weekly, monthly, yearly"):
    hour = today's 24 hours, day = the last 30 days, month = the last 12 months, year = every year since counting
    began. Without it `days` decides (hours for 1–2 days, else days)."""
    from collections import defaultdict
    from datetime import datetime, time as dtime

    from .. import ai_usage

    ai_usage.flush()  # what this worker counted so far shows at once
    today = bd_now().date()
    if not scale:
        scale = "hour" if days <= 2 else "day"
        start = datetime.combine(today - timedelta(days=days - 1), dtime.min).strftime("%Y-%m-%dT%H")
    elif scale == "hour":
        start = f"{today.isoformat()}T00"
    elif scale == "day":
        start = f"{(today - timedelta(days=29)).isoformat()}T00"
    elif scale == "month":
        y, m = today.year, today.month - 11
        while m < 1:
            y, m = y - 1, m + 12
        start = f"{y:04d}-{m:02d}-01T00"
    else:
        first_row = db.query(models.AiModelUsage.hour).order_by(models.AiModelUsage.hour.asc()).first()
        start = f"{min(int(first_row[0][:4]) if first_row else today.year, today.year - 2):04d}-01-01T00"
    q = db.query(models.AiModelUsage).filter(models.AiModelUsage.hour >= start)
    if user_id:
        q = q.filter(models.AiModelUsage.user_id == ("" if user_id == "system" else user_id))
    if model:
        q = q.filter(models.AiModelUsage.model == model)
    rows = q.all()
    # BEFORE the ledger began (user, 20 Dec 2026: "ai token usage chart e kisu dekha jacche na" — it counts only from
    # the update on): the guest replies' own token counts (social_ai_logs.usage) fill the time before its first row,
    # as "system" / guest_reply. Never the same hour twice.
    history_until = ""
    if user_id in ("", "system"):
        from types import SimpleNamespace

        first_ledger = db.query(models.AiModelUsage.hour).order_by(models.AiModelUsage.hour.asc()).first()
        history_until = first_ledger[0] if first_ledger else (bd_now() + timedelta(hours=1)).strftime("%Y-%m-%dT%H")
        old = db.query(models.SocialAiLog.model, models.SocialAiLog.usage, models.SocialAiLog.created_at).filter(
            models.SocialAiLog.created_at >= datetime.strptime(start, "%Y-%m-%dT%H"),
            models.SocialAiLog.created_at < datetime.strptime(history_until, "%Y-%m-%dT%H"))
        if model:
            old = old.filter(models.SocialAiLog.model == model)
        merged: dict = {}
        for m_name, usage, at in old.yield_per(1000):
            if not isinstance(usage, dict) or not at:
                continue
            key = (at.strftime("%Y-%m-%dT%H"), m_name or "?")
            box = merged.setdefault(key, [0, 0, 0, 0])
            box[0] += int(usage.get("calls") or 0) or 1
            box[1] += int(usage.get("input") or 0)
            box[2] += int(usage.get("output") or 0)
            box[3] += int(usage.get("cache_read") or 0)
        rows = rows + [SimpleNamespace(hour=h, user_id="", provider="", model=m_name, task="guest_reply", calls=v[0],
                                       failed=0, input_tokens=v[1], output_tokens=v[2], cache_read=v[3])
                       for (h, m_name), v in merged.items() if v[1] or v[2] or v[3]]
    hourly = scale == "hour"
    cut = {"hour": 13, "day": 10, "month": 7, "year": 4}[scale]
    names = {u.id: (u.name or u.username or u.id) for u in db.query(models.User.id, models.User.name, models.User.username)
             .filter(models.User.id.in_({r.user_id for r in rows if r.user_id})).all()}

    def who(uid: str) -> str:
        return uid or "system"

    def label(uid: str) -> str:
        return names.get(uid, "মুছে ফেলা ইউজার") if uid else "সিস্টেম (অতিথির AI / কাজ)"

    zero = lambda: {"calls": 0, "failed": 0, "input": 0, "output": 0, "cached": 0, "tokens": 0}  # noqa: E731
    total = zero()
    per_user = defaultdict(lambda: {**zero(), "models": defaultdict(int), "tasks": defaultdict(int), "last": ""})
    per_model = defaultdict(lambda: {**zero(), "provider": "", "users": set()})
    series = defaultdict(lambda: {"by_model": defaultdict(int), "by_user": defaultdict(int), "calls": 0})
    for r in rows:
        tokens = int(r.input_tokens or 0) + int(r.output_tokens or 0) + int(r.cache_read or 0)
        for box in (total, per_user[who(r.user_id)], per_model[r.model or "?"]):
            box["calls"] += r.calls or 0
            box["failed"] += r.failed or 0
            box["input"] += int(r.input_tokens or 0)
            box["output"] += int(r.output_tokens or 0)
            box["cached"] += int(r.cache_read or 0)
            box["tokens"] += tokens
        u = per_user[who(r.user_id)]
        u["models"][r.model or "?"] += tokens
        u["tasks"][r.task or "other"] += r.calls or 0
        u["last"] = max(u["last"], r.hour)
        m = per_model[r.model or "?"]
        m["provider"] = r.provider or m["provider"]
        m["users"].add(who(r.user_id))
        t = r.hour[:cut]
        series[t]["by_model"][r.model or "?"] += tokens
        series[t]["by_user"][who(r.user_id)] += tokens
        series[t]["calls"] += r.calls or 0
    # every bucket of the period, empty ones too (the graph's time axis stays even)
    buckets: list[str] = []
    first = datetime.strptime(start, "%Y-%m-%dT%H")
    now = bd_now().replace(tzinfo=None)
    if scale == "hour":  # today's every hour (still to come = empty)
        hours = 24 if start[:10] == today.isoformat() else int((now - first).total_seconds() // 3600) + 1  # days=2: since yesterday
        buckets = [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(hours)]
    elif scale == "day":
        buckets = [(first.date() + timedelta(days=i)).isoformat() for i in range((today - first.date()).days + 1)]
    elif scale == "month":
        y, m = first.year, first.month
        while (y, m) <= (today.year, today.month):
            buckets.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    else:
        buckets = [f"{y:04d}" for y in range(first.year, today.year + 1)]
    task_label = lambda t: TASK_LABELS.get(t, t)  # noqa: E731
    return {
        "days": days, "hourly": hourly, "scale": scale, "since": start[:10], "total": total,
        "history_until": history_until if history_until > start else "",
        "users": sorted([{"id": k, "name": label("" if k == "system" else k), **{x: v[x] for x in zero()},
                          "last": v["last"], "models": dict(v["models"]),
                          "tasks": [{"key": t, "label": task_label(t), "calls": n} for t, n in sorted(v["tasks"].items(), key=lambda i: -i[1])]}
                         for k, v in per_user.items()], key=lambda x: -x["tokens"]),
        "models": sorted([{"model": k, "provider": v["provider"], "people": len(v["users"]), **{x: v[x] for x in zero()}}
                          for k, v in per_model.items()], key=lambda x: -x["tokens"]),
        "series": [{"t": b, "calls": series[b]["calls"] if b in series else 0,
                    "by_model": dict(series[b]["by_model"]) if b in series else {},
                    "by_user": dict(series[b]["by_user"]) if b in series else {}} for b in buckets],
        "user_names": {who(k): label(k) for k in {r.user_id for r in rows}},
        "measuring": "প্রতিটি AI কলের টোকেন (ইনপুট + আউটপুট + ক্যাশ থেকে পড়া); কী জিজ্ঞেস / উত্তর হলো তা রাখা হয় না",
    }


@router.get("")
def get_resource_usage(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    _super_admin: models.User = Depends(require_super_admin),
):
    database_bytes, storage_by_feature = _database_storage(db)
    upload_bytes, upload_by_feature = _directory_sizes(settings.upload_dir)
    recordings_bytes = _call_recording_size(settings.call_recordings_dir)
    storage_by_feature["tasks"] += recordings_bytes
    for feature, size in upload_by_feature.items():
        storage_by_feature[feature] += size
    storage_by_feature["other"] += max(0, upload_bytes - sum(upload_by_feature.values()))

    from .. import cpu_meter

    try:
        cpu_meter.flush()  # what this worker measured so far shows at once
    except Exception:  # noqa: BLE001
        logger.warning("CPU usage flush failed", exc_info=True)
    cpu_report = _cpu_report(db, days)
    cpu_by_feature = {x["key"]: x for x in cpu_report["by_feature"]}
    parts = _parts(_table_sizes(db), upload_by_feature)
    categories = [
        {
            "key": feature,
            "label": label,
            "storage_bytes": storage_by_feature[feature],
            "cpu_seconds": cpu_by_feature.get(feature, {}).get("cpu_seconds", 0.0),
            "calls": cpu_by_feature.get(feature, {}).get("calls", 0),
            "tasks": cpu_by_feature.get(feature, {}).get("tasks", []),
            "parts": parts.get(feature, []),
        }
        for feature, label in FEATURES
    ]
    cpu = container_cpu_usage()
    return {
        "total_storage_bytes": database_bytes + upload_bytes + recordings_bytes,
        "database_bytes": database_bytes,
        "uploads_bytes": upload_bytes,
        "call_recordings_bytes": recordings_bytes,
        "cpu_usage_percent": cpu["percent"],
        "cpu_capacity_cores": cpu["capacity"],
        "cpu_usage_available": cpu["available"],
        "categories": categories,
        "cpu_period": {k: cpu_report[k] for k in ("days", "since", "total_seconds", "measuring_since")},
        "ai_model": _ai_model_usage(db, days),
        "measured_at": bd_now().isoformat(),
    }
