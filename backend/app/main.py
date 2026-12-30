import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
# from . import models
from app import models
from .auth import hash_password
from .config import settings
from .database import Base, SessionLocal, engine
# from .routers import app_settings, auth, customers, dashboard, notifications, projects, public, reports, tasks, users, registrations
from .routers import stages as stages_router
from .routers import claude_connect as claude_connect_router
from .routers import banners as banners_router
from .routers import agent, app_settings, auth, customers, dashboard, followups, notifications, performance, projects, public, realtime, registrations, reports, software_feedback, tasks, users
from .routers import email_templates
from .routers import nav_badges as nav_badges_router
from . import web_push as _web_push  # noqa: F401 — push-after-commit listener
from .routers import call_logs
from .routers import pbx as pbx_router  # নিজস্ব PBX সার্ভার (Settings → SIP নম্বর তালিকা)
from .routers import call_center as call_center_router  # কল ম্যানেজমেন্ট (/admin/calls)
from .routers import call_recents as call_recents_router  # কল তালিকা (/admin/calls?tab=recents)
from .routers import omni_proxy, social_omni
from .routers import hermes_agent as hermes_agent_router
from .routers import telegram_setup as telegram_setup_router
from .routers import youtube as youtube_router
from .routers import notify_lists as notify_lists_router
from .routers import ai_chat_store as ai_chat_store_router
from .routers import data_compression as data_compression_router
from .routers import social_meta as social_meta_router  # noqa: E402
from .routers import access_grants, ai_brain, chat, directory, groups, knowledge as knowledge_router, knowledge_sheets as knowledge_sheets_router, resource_usage, roles, sheets, social, social_agent, social_comments, social_export, social_posts as social_posts_router, ai_semantic as ai_semantic_router, ai_suggest as ai_suggest_router, sample_data as demo_data_router, program_sheet as program_sheet_router, program_sheets as program_sheets_router, social_leads, social_profiles, super_admins, user_fields
from .permissions import seed_roles
from .routers.notifications import notify as create_notification
from .routers import workflows as workflows_router
from .routers import agent_tools as agent_tools_router
from .routers import suggest as suggest_router
from .routers import activity as activity_router  # দৈনিক পরিবর্তন (/admin/activity)
from .routers import insights as insights_router  # সেটিংস → বিশ্লেষণ
from .routers import reminder_automations as reminder_automations_router
from . import activity_journal as _activity_journal  # installs the change journal hook
from . import partner_api
from .realtime import broker
from .rate_limit import rate_limiter
from .models import bd_now

if not logging.getLogger().handlers:
    # one readable line per event in `docker compose logs backend`
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
# httpx writes every request's full address at INFO; an address can hold a key / token (Meta, Telegram)
for _noisy in ("httpx", "httpx2", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

os.makedirs(settings.upload_dir, exist_ok=True)

scheduler = AsyncIOScheduler(timezone=models.BD_TZ)


def _seed_initial_admin():
    """Make sure a Super Admin exists.

    - If a Super Admin already exists nothing is promoted: several Super Admins are
      allowed and the role can be handed over, so the initial account must NOT be
      re-promoted on every restart. (RESET_ADMIN_PASSWORD_ON_START=true still resets
      the initial admin's password for one boot, as an emergency recovery.)
    - If there is no Super Admin at all, the INITIAL_ADMIN_EMAIL account is promoted,
      or created when it does not exist.
    - Other admins (e.g. group admins) are never touched.
    """
    db = SessionLocal()
    try:
        admin_email = settings.initial_admin_email.lower().strip()
        admin_username = (admin_email.split("@")[0] if "@" in admin_email else admin_email).strip() or "admin"
        matching = (
            db.query(models.User)
            .filter((models.User.email == admin_email) | (models.User.username == admin_username))
            .order_by(models.User.created_at)
            .first()
        )

        has_super = (
            db.query(models.User)
            .filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True))
            .first()
            is not None
        )
        if has_super:
            if matching is not None and settings.reset_admin_password_on_start:
                matching.password_hash = hash_password(settings.initial_admin_password)
                db.commit()
                logger.warning("Initial admin password was reset from INITIAL_ADMIN_PASSWORD")
            return

        if matching is not None:
            matching.role = "admin"
            matching.is_super_admin = True
            matching.is_active = True
            if not matching.name:
                matching.name = settings.initial_admin_name
            if not matching.username:
                matching.username = admin_username
            if settings.reset_admin_password_on_start:
                matching.password_hash = hash_password(settings.initial_admin_password)
            db.commit()
            return

        db.add(
            models.User(
                name=settings.initial_admin_name,
                username=admin_username,
                email=admin_email,
                password_hash=hash_password(settings.initial_admin_password),
                role="admin",
                is_super_admin=True,
                is_active=True,
            )
        )
        try:
            db.commit()
        except IntegrityError:
            # several workers start at once on a fresh database: another one created it first
            db.rollback()
    finally:
        db.close()


def initialize_database() -> None:
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:  # pragma: no cover - defensive startup behavior
        if settings.database_url.startswith("sqlite"):
            logger.warning("Schema creation failed; resetting SQLite database: %s", exc)
            try:
                Base.metadata.drop_all(bind=engine)
                Base.metadata.create_all(bind=engine)
            except Exception as reset_exc:  # pragma: no cover - defensive startup behavior
                logger.warning("Database reset failed: %s", reset_exc)
                return
        else:
            logger.warning("Database initialization skipped: %s", exc)
            return

    with engine.begin() as connection:
        inspector = inspect(connection)
        migrations = {
            ("tasks", "group_id"): "ALTER TABLE tasks ADD COLUMN group_id VARCHAR",
            ("users", "age"): "ALTER TABLE users ADD COLUMN age INTEGER",
            ("users", "gender"): "ALTER TABLE users ADD COLUMN gender VARCHAR DEFAULT ''",
            ("users", "address"): "ALTER TABLE users ADD COLUMN address VARCHAR DEFAULT ''",
            ("users", "can_manage_customers"): "ALTER TABLE users ADD COLUMN can_manage_customers BOOLEAN DEFAULT false",
            ("users", "is_super_admin"): "ALTER TABLE users ADD COLUMN is_super_admin BOOLEAN DEFAULT false",
            ("users", "can_use_ai_chat_widget"): "ALTER TABLE users ADD COLUMN can_use_ai_chat_widget BOOLEAN DEFAULT false",
            ("users", "can_manual_lead_entry"): "ALTER TABLE users ADD COLUMN can_manual_lead_entry BOOLEAN DEFAULT false",
            ("users", "can_create_events"): "ALTER TABLE users ADD COLUMN can_create_events BOOLEAN DEFAULT false",
            ("users", "daily_task_limit"): "ALTER TABLE users ADD COLUMN daily_task_limit INTEGER",
            ("users", "daily_followup_limit"): "ALTER TABLE users ADD COLUMN daily_followup_limit INTEGER",
            ("users", "phone"): "ALTER TABLE users ADD COLUMN phone VARCHAR DEFAULT ''",
            ("users", "username"): "ALTER TABLE users ADD COLUMN username VARCHAR DEFAULT ''",
            ("users", "designation"): "ALTER TABLE users ADD COLUMN designation VARCHAR DEFAULT ''",
            ("users", "center"): "ALTER TABLE users ADD COLUMN center VARCHAR DEFAULT ''",
            ("users", "profile_image_url"): "ALTER TABLE users ADD COLUMN profile_image_url VARCHAR DEFAULT ''",
            ("users", "password_hash"): "ALTER TABLE users ADD COLUMN password_hash VARCHAR",
            ("users", "is_active"): "ALTER TABLE users ADD COLUMN is_active BOOLEAN DEFAULT true",
            ("users", "updated_at"): "ALTER TABLE users ADD COLUMN updated_at TIMESTAMP",
            ("projects", "published"): "ALTER TABLE projects ADD COLUMN published BOOLEAN DEFAULT false",
            ("projects", "title_part1"): "ALTER TABLE projects ADD COLUMN title_part1 VARCHAR DEFAULT ''",
            ("projects", "title_part2"): "ALTER TABLE projects ADD COLUMN title_part2 VARCHAR DEFAULT ''",
            ("projects", "place"): "ALTER TABLE projects ADD COLUMN place VARCHAR DEFAULT ''",
            ("projects", "event_date"): "ALTER TABLE projects ADD COLUMN event_date TIMESTAMP",
            ("projects", "display_date"): "ALTER TABLE projects ADD COLUMN display_date VARCHAR DEFAULT ''",
            ("projects", "display_time"): "ALTER TABLE projects ADD COLUMN display_time VARCHAR DEFAULT ''",
            ("projects", "home_registration_instruction"): "ALTER TABLE projects ADD COLUMN home_registration_instruction TEXT DEFAULT ''",
            ("projects", "registration_instruction"): "ALTER TABLE projects ADD COLUMN registration_instruction TEXT DEFAULT ''",
            ("projects", "max_registrations"): "ALTER TABLE projects ADD COLUMN max_registrations INTEGER",
            ("projects", "ecard_image_path"): "ALTER TABLE projects ADD COLUMN ecard_image_path VARCHAR",
            ("projects", "ecard_image_remote_url"): "ALTER TABLE projects ADD COLUMN ecard_image_remote_url VARCHAR",
            ("projects", "registration_email_subject"): "ALTER TABLE projects ADD COLUMN registration_email_subject VARCHAR DEFAULT ''",
            ("projects", "registration_email_html"): "ALTER TABLE projects ADD COLUMN registration_email_html TEXT DEFAULT ''",
            ("projects", "registration_email_cc_enabled"): "ALTER TABLE projects ADD COLUMN registration_email_cc_enabled BOOLEAN DEFAULT false",
            ("projects", "registration_email_cc_list"): "ALTER TABLE projects ADD COLUMN registration_email_cc_list JSON DEFAULT '[]'",
            ("projects", "enable_payment"): "ALTER TABLE projects ADD COLUMN enable_payment BOOLEAN DEFAULT false",
            ("projects", "payment_amount"): "ALTER TABLE projects ADD COLUMN payment_amount INTEGER DEFAULT 0",
            ("projects", "auto_email_on_payment"): "ALTER TABLE projects ADD COLUMN auto_email_on_payment BOOLEAN DEFAULT false",
            ("projects", "email_template_payment"): "ALTER TABLE projects ADD COLUMN email_template_payment VARCHAR DEFAULT ''",
            ("projects", "updated_at"): "ALTER TABLE projects ADD COLUMN updated_at TIMESTAMP",
            ("customers", "email_opt_out"): "ALTER TABLE customers ADD COLUMN email_opt_out BOOLEAN DEFAULT false",
            ("agent_audit_log", "run_id"): "ALTER TABLE agent_audit_log ADD COLUMN run_id BIGINT",
            ("project_permissions", "can_view"): "ALTER TABLE project_permissions ADD COLUMN can_view BOOLEAN DEFAULT true",
            ("project_permissions", "can_view_registrations"): "ALTER TABLE project_permissions ADD COLUMN can_view_registrations BOOLEAN DEFAULT false",
            ("project_permissions", "can_edit_event"): "ALTER TABLE project_permissions ADD COLUMN can_edit_event BOOLEAN DEFAULT false",
            ("project_permissions", "can_edit_fields"): "ALTER TABLE project_permissions ADD COLUMN can_edit_fields BOOLEAN DEFAULT false",
            ("project_permissions", "can_publish"): "ALTER TABLE project_permissions ADD COLUMN can_publish BOOLEAN DEFAULT false",
            ("project_permissions", "can_export"): "ALTER TABLE project_permissions ADD COLUMN can_export BOOLEAN DEFAULT false",
            ("project_permissions", "can_manage_tasks"): "ALTER TABLE project_permissions ADD COLUMN can_manage_tasks BOOLEAN DEFAULT false",
            ("registrations", "customer_id"): "ALTER TABLE registrations ADD COLUMN customer_id VARCHAR",
            ("registrations", "email_status"): "ALTER TABLE registrations ADD COLUMN email_status VARCHAR DEFAULT 'not_requested'",
            ("registrations", "email_error"): "ALTER TABLE registrations ADD COLUMN email_error TEXT DEFAULT ''",
            ("registrations", "program_date"): "ALTER TABLE registrations ADD COLUMN program_date TIMESTAMP",
            ("registrations", "entered_by"): "ALTER TABLE registrations ADD COLUMN entered_by VARCHAR",
            ("projects", "published_at"): "ALTER TABLE projects ADD COLUMN published_at TIMESTAMP",
            ("daily_reports", "extra_data"): "ALTER TABLE daily_reports ADD COLUMN extra_data JSON",
            ("customers", "location"): "ALTER TABLE customers ADD COLUMN location VARCHAR DEFAULT ''",
            ("customers", "profile_image_url"): "ALTER TABLE customers ADD COLUMN profile_image_url VARCHAR DEFAULT ''",
            ("customers", "profession"): "ALTER TABLE customers ADD COLUMN profession VARCHAR DEFAULT ''",
            ("customers", "age"): "ALTER TABLE customers ADD COLUMN age INTEGER",
            ("customers", "stage"): "ALTER TABLE customers ADD COLUMN stage VARCHAR DEFAULT ''",
            ("customers", "customer_problem"): "ALTER TABLE customers ADD COLUMN customer_problem TEXT DEFAULT ''",
            ("customers", "executive_remarks"): "ALTER TABLE customers ADD COLUMN executive_remarks TEXT DEFAULT ''",
            ("customers", "first_following_date"): "ALTER TABLE customers ADD COLUMN first_following_date TIMESTAMP",
            ("customers", "next_following_date"): "ALTER TABLE customers ADD COLUMN next_following_date TIMESTAMP",
            ("tasks", "customer_id"): "ALTER TABLE tasks ADD COLUMN customer_id VARCHAR",
            ("tasks", "full_name_update"): "ALTER TABLE tasks ADD COLUMN full_name_update VARCHAR DEFAULT ''",
            ("tasks", "location"): "ALTER TABLE tasks ADD COLUMN location VARCHAR DEFAULT ''",
            ("tasks", "profession"): "ALTER TABLE tasks ADD COLUMN profession VARCHAR DEFAULT ''",
            ("tasks", "age"): "ALTER TABLE tasks ADD COLUMN age INTEGER",
            ("tasks", "customer_problem"): "ALTER TABLE tasks ADD COLUMN customer_problem TEXT DEFAULT ''",
            ("tasks", "executive_remarks"): "ALTER TABLE tasks ADD COLUMN executive_remarks TEXT DEFAULT ''",
            ("tasks", "stage"): "ALTER TABLE tasks ADD COLUMN stage VARCHAR DEFAULT ''",
            ("tasks", "first_following_date"): "ALTER TABLE tasks ADD COLUMN first_following_date TIMESTAMP",
            ("tasks", "next_following_date"): "ALTER TABLE tasks ADD COLUMN next_following_date TIMESTAMP",
            ("tasks", "manual_lead_data"): "ALTER TABLE tasks ADD COLUMN manual_lead_data JSON DEFAULT '{}'",
            ("tasks", "assigned_at"): "ALTER TABLE tasks ADD COLUMN assigned_at TIMESTAMP",
            ("tasks", "followup_id"): "ALTER TABLE tasks ADD COLUMN followup_id INTEGER",
            ("tasks", "root_task_id"): "ALTER TABLE tasks ADD COLUMN root_task_id INTEGER",
            ("tasks", "followup_reason"): "ALTER TABLE tasks ADD COLUMN followup_reason TEXT DEFAULT ''",
            ("tasks", "followup_extra_data"): "ALTER TABLE tasks ADD COLUMN followup_extra_data JSON DEFAULT '{}'",
            ("notifications", "target_url"): "ALTER TABLE notifications ADD COLUMN target_url VARCHAR",
            ("users", "extra_data"): "ALTER TABLE users ADD COLUMN extra_data JSON DEFAULT '{}'",
            ("chat_messages", "kind"): "ALTER TABLE chat_messages ADD COLUMN kind VARCHAR DEFAULT 'text'",
            ("chat_messages", "attachment_url"): "ALTER TABLE chat_messages ADD COLUMN attachment_url VARCHAR",
            ("chat_messages", "attachment_name"): "ALTER TABLE chat_messages ADD COLUMN attachment_name VARCHAR",
            ("chat_messages", "attachment_size"): "ALTER TABLE chat_messages ADD COLUMN attachment_size INTEGER",
            ("chat_messages", "attachment_mime"): "ALTER TABLE chat_messages ADD COLUMN attachment_mime VARCHAR",
            ("executive_sessions", "proper_work_minutes"): "ALTER TABLE executive_sessions ADD COLUMN proper_work_minutes FLOAT DEFAULT 0",
            ("daily_reports", "time3_start"): "ALTER TABLE daily_reports ADD COLUMN time3_start VARCHAR DEFAULT ''",
            ("daily_reports", "time3_end"): "ALTER TABLE daily_reports ADD COLUMN time3_end VARCHAR DEFAULT ''",
            ("call_logs", "provider"): "ALTER TABLE call_logs ADD COLUMN provider VARCHAR DEFAULT ''",
            ("call_logs", "started_at"): "ALTER TABLE call_logs ADD COLUMN started_at TIMESTAMP",
            ("call_logs", "ended_at"): "ALTER TABLE call_logs ADD COLUMN ended_at TIMESTAMP",
            ("feed_ads", "after_posts"): "ALTER TABLE feed_ads ADD COLUMN after_posts INTEGER",
            ("feed_ads", "created_by"): "ALTER TABLE feed_ads ADD COLUMN created_by VARCHAR",
            ("feed_ads", "updated_at"): "ALTER TABLE feed_ads ADD COLUMN updated_at TIMESTAMP",
            ("groups", "image_original_url"): "ALTER TABLE groups ADD COLUMN image_original_url VARCHAR DEFAULT ''",
            ("users", "profile_image_original_url"): "ALTER TABLE users ADD COLUMN profile_image_original_url VARCHAR DEFAULT ''",
            ("customers", "profile_image_original_url"): "ALTER TABLE customers ADD COLUMN profile_image_original_url VARCHAR DEFAULT ''",
            ("registrations", "device_id"): "ALTER TABLE registrations ADD COLUMN device_id VARCHAR",
            ("payments", "return_base"): "ALTER TABLE payments ADD COLUMN return_base VARCHAR DEFAULT ''",
            ("projects", "group_id"): "ALTER TABLE projects ADD COLUMN group_id VARCHAR",
            ("projects", "registration_total"): "ALTER TABLE projects ADD COLUMN registration_total BIGINT NOT NULL DEFAULT 0",
            ("groups", "extra_fields"): "ALTER TABLE groups ADD COLUMN extra_fields JSON DEFAULT '[]'",
            ("customers", "mobile_key"): "ALTER TABLE customers ADD COLUMN mobile_key VARCHAR",
            ("customers", "email_key"): "ALTER TABLE customers ADD COLUMN email_key VARCHAR",
            ("tasks", "auto_assigned"): "ALTER TABLE tasks ADD COLUMN auto_assigned BOOLEAN NOT NULL DEFAULT false",
            ("tasks", "auto_assigned_from_task_id"): "ALTER TABLE tasks ADD COLUMN auto_assigned_from_task_id BIGINT",
            ("tasks", "auto_assign_source"): "ALTER TABLE tasks ADD COLUMN auto_assign_source VARCHAR NOT NULL DEFAULT ''",
            ("tasks", "is_next_followup"): "ALTER TABLE tasks ADD COLUMN is_next_followup BOOLEAN NOT NULL DEFAULT false",
            ("banners", "style"): "ALTER TABLE banners ADD COLUMN style JSON NOT NULL DEFAULT '{}'",
            ("projects", "helpline_number"): "ALTER TABLE projects ADD COLUMN helpline_number VARCHAR NOT NULL DEFAULT ''",
            ("registrations", "complete"): "ALTER TABLE registrations ADD COLUMN complete BOOLEAN NOT NULL DEFAULT true",
            ("registrations", "mobile_key"): "ALTER TABLE registrations ADD COLUMN mobile_key VARCHAR",
            ("registrations", "email_key"): "ALTER TABLE registrations ADD COLUMN email_key VARCHAR",
            ("registrations", "attended"): "ALTER TABLE registrations ADD COLUMN attended BOOLEAN NOT NULL DEFAULT false",
            ("registrations", "attend_count"): "ALTER TABLE registrations ADD COLUMN attend_count INTEGER NOT NULL DEFAULT 0",
            ("customers", "father_name"): "ALTER TABLE customers ADD COLUMN father_name VARCHAR NOT NULL DEFAULT ''",
            ("customers", "mother_name"): "ALTER TABLE customers ADD COLUMN mother_name VARCHAR NOT NULL DEFAULT ''",
            ("customers", "followup_active"): "ALTER TABLE customers ADD COLUMN followup_active BOOLEAN NOT NULL DEFAULT true",
            ("tasks", "drop_reason"): "ALTER TABLE tasks ADD COLUMN drop_reason TEXT NOT NULL DEFAULT ''",
            ("claude_connections", "first_connected_at"): "ALTER TABLE claude_connections ADD COLUMN first_connected_at TIMESTAMP",
            ("claude_connections", "last_connected_at"): "ALTER TABLE claude_connections ADD COLUMN last_connected_at TIMESTAMP",
            ("claude_connections", "client_name"): "ALTER TABLE claude_connections ADD COLUMN client_name VARCHAR NOT NULL DEFAULT ''",
        }
        added: set[tuple[str, str]] = set()
        for (table, column), statement in migrations.items():
            if table in inspector.get_table_names() and column not in {item["name"] for item in inspector.get_columns(table)}:
                connection.execute(text(statement))
                added.add((table, column))
        if ("customers", "mobile_key") in added:
            from . import contact_keys
            rows = connection.execute(text("SELECT id, mobile, email FROM customers")).all()
            for row in rows:
                connection.execute(
                    text("UPDATE customers SET mobile_key = :mk, email_key = :ek WHERE id = :id"),
                    {"id": row.id, "mk": contact_keys.phone_key(row.mobile) or None,
                     "ek": contact_keys.email_key(row.email) or None},
                )
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_customers_mobile_key ON customers (mobile_key)"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_customers_email_key ON customers (email_key)"))
        if ("registrations", "mobile_key") in added:
            import json as _json
            from . import contact_keys
            for row in connection.execute(text("SELECT id, data FROM registrations")).all():
                data = row.data if isinstance(row.data, dict) else _json.loads(row.data or "{}")
                connection.execute(
                    text("UPDATE registrations SET mobile_key = :mk, email_key = :ek WHERE id = :id"),
                    {"id": row.id, "mk": contact_keys.phone_key(data.get("mobile")) or None,
                     "ek": contact_keys.email_key(data.get("email")) or None},
                )
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_registrations_project_mobile_key ON registrations (project_id, mobile_key)"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_registrations_project_email_key ON registrations (project_id, email_key)"))
        if ("projects", "helpline_number") in added:
            from .contact_keys import DEFAULT_HELPLINE
            connection.execute(text("UPDATE projects SET helpline_number = :h"), {"h": DEFAULT_HELPLINE})
        # image links saved as "/<absolute UPLOAD_DIR>/<file>" (old bug) → "/uploads/<file>"
        for table, cols in (("users", ("profile_image_url", "profile_image_original_url")),
                            ("customers", ("profile_image_url", "profile_image_original_url")),
                            ("groups", ("image_url", "image_original_url"))):
            if table not in inspector.get_table_names():
                continue
            have = {item["name"] for item in inspector.get_columns(table)}
            for col in cols:
                if col not in have:
                    continue
                rows = connection.execute(text(
                    f"SELECT id, {col} AS url FROM {table} WHERE {col} LIKE '/%' AND {col} NOT LIKE '/uploads/%'"
                )).all()
                for row in rows:
                    name = row.url.replace("\\", "/").rsplit("/", 1)[-1]
                    connection.execute(text(f"UPDATE {table} SET {col} = :u WHERE id = :id"), {"u": f"/uploads/{name}", "id": row.id})
        if ("tasks", "is_next_followup") in added:
            # follow-ups the completion cycle made before the column existed
            connection.execute(text(
                "UPDATE tasks SET is_next_followup = true WHERE followup_id IS NOT NULL AND root_task_id IS NOT NULL"
            ))

        # v15 group scope: link existing guests once (dev / legacy initializer)
        from . import scope_backfill
        if connection.execute(text("SELECT COUNT(*) FROM customer_groups")).scalar() == 0:
            scope_backfill.run(connection)

        if engine.dialect.name != "sqlite" and "feed_ads" in inspector.get_table_names():
            original = connection.execute(text(
                "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c "
                "JOIN pg_class t ON c.conrelid = t.oid "
                "WHERE t.relname = 'feed_ads' AND c.conname = 'ck_feed_ad_placement'"
            )).scalar()
            expected = "CHECK (placement IN ('first', 'after', 'banner'))"
            if original is None:
                connection.execute(text(
                    "ALTER TABLE feed_ads ADD CONSTRAINT ck_feed_ad_placement "
                    "CHECK (placement IN ('first', 'after', 'banner'))"
                ))
            elif original != expected:
                connection.execute(text("ALTER TABLE feed_ads DROP CONSTRAINT IF EXISTS ck_feed_ad_placement"))
                connection.execute(text(
                    "ALTER TABLE feed_ads ADD CONSTRAINT ck_feed_ad_placement "
                    "CHECK (placement IN ('first', 'after', 'banner'))"
                ))

        if "users" in inspector.get_table_names():
            rows = connection.execute(text("SELECT id, email, username FROM users ORDER BY created_at, id")).mappings().all()
            used: set[str] = set()
            for row in rows:
                base = (row["username"] or (row["email"] or "").split("@")[0] or "user").strip().lower()
                base = "".join(char for char in base if char.isalnum() or char in "._-") or "user"
                candidate = base
                suffix = 2
                while candidate in used:
                    candidate = f"{base}{suffix}"
                    suffix += 1
                used.add(candidate)
                if row["username"] != candidate:
                    connection.execute(
                        text("UPDATE users SET username = :username WHERE id = :user_id"),
                        {"username": candidate, "user_id": row["id"]},
                    )
        if engine.dialect.name != "sqlite":
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_registrations_project_id ON registrations (project_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_registrations_email_status ON registrations (email_status)"
            ))

    try:
        db = SessionLocal()
        try:
            profession_fields = db.query(models.FormField).filter(models.FormField.key == "profession").all()
            for field in profession_fields:
                field.type = "select"
                field.options = list(projects.PROFESSION_OPTIONS)
            if profession_fields:
                db.commit()
        finally:
            db.close()
        _sync_registration_tasks()
        from . import counters

        _cdb = SessionLocal()
        try:
            counters.recount_all(_cdb)  # dev/test DBs are small: keep counters exact
        finally:
            _cdb.close()
    except Exception as exc:  # pragma: no cover - defensive startup behavior
        logger.warning("Admin seeding / task sync skipped: %s", exc)


def _sync_registration_tasks():
    """Create the missing lead task for any registration that has none —
    one set-based query (anti-join), so it stays instant with 1M rows."""
    db = SessionLocal()
    try:
        missing = (
            db.query(models.Registration)
            .outerjoin(models.Task, models.Task.registration_id == models.Registration.id)
            .filter(models.Task.id.is_(None))
            .limit(5000)
            .all()
        )
        for reg in missing:
            lead_name = (reg.data or {}).get("full_name") or (reg.customer.full_name if reg.customer else "") or "Unknown"
            proj_name = reg.project.name if reg.project else "Event"
            db.add(models.Task(
                title=f"New registration — {lead_name} ({proj_name})",
                description=f"Registration {reg.reg_id}",
                assigned_to="",
                created_by=None,
                project_id=reg.project_id,
                registration_id=reg.id,
                customer_id=reg.customer_id,
                status="pending",
            ))
        db.commit()
    except Exception as exc:
        logger.warning("Registration tasks sync skipped: %s", exc)
    finally:
        db.close()



is_production = settings.environment.lower() == "production"
FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend_dist"
app = FastAPI(
    title="Quantum Foundation Registration API",
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)

class RequestGuard:
    """Pure-ASGI (no per-request overhead of BaseHTTPMiddleware):
    * security headers on every API and frontend response,
    * a warning in the log for any request slower than SLOW_REQUEST_MS, so the
      pages that still feel slow in production show up by name."""

    _HEADERS = [
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"SAMEORIGIN"),
        (b"referrer-policy", b"strict-origin-when-cross-origin"),
        (
            b"content-security-policy",
            b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net; img-src 'self' data: blob: https:; media-src 'self' data: blob: https:; connect-src 'self' wss: https:; frame-src https:; object-src 'none'; base-uri 'self'; form-action 'self' https:; frame-ancestors 'self'",
        ),
        (
            b"permissions-policy",
            b"accelerometer=(), autoplay=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), payment=(), usb=()",
        ),
        (b"strict-transport-security", b"max-age=31536000"),
    ]

    def __init__(self, app):
        self.app = app
        self.slow_ms = int(os.getenv("SLOW_REQUEST_MS", "1500"))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        import time as _time

        started = _time.perf_counter()
        status_holder = {}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                headers += [(k, v) for k, v in self._HEADERS if k not in present]
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = (_time.perf_counter() - started) * 1000
            if elapsed > self.slow_ms and not scope.get("path", "").startswith("/api/ws"):
                logger.warning("slow request %s %s -> %s in %.0f ms", scope.get("method"), scope.get("path"),
                               status_holder.get("status"), elapsed)


app.add_middleware(RequestGuard)
from . import cpu_meter as _cpu_meter  # noqa: E402

app.add_middleware(_cpu_meter.Middleware)  # which feature / task each request's CPU belongs to (Resource ব্যবহার)


@app.middleware("http")
async def _site_address(request, call_next):
    """Remember the address the browser is on, so every link the server writes
    (e-mails, reset, verify, registration …) uses it — see site_url.py."""
    from fastapi.concurrency import run_in_threadpool

    from . import site_url
    from .database import SessionLocal

    token = site_url.set_current(site_url.base_from_request(request.headers, request.url.scheme))
    try:
        await run_in_threadpool(site_url.remember, SessionLocal)
        return await call_next(request)
    finally:
        site_url.reset_current(token)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
# compress JSON bigger than 1 KB (lists, sheets) when the API is reached directly
from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402

app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)

from fastapi import Request as _Request  # noqa: E402
from fastapi.responses import JSONResponse as _JSONResponse  # noqa: E402


@app.exception_handler(Exception)
async def _unhandled(request: _Request, exc: Exception):
    """Any unexpected error: logged with its path for the admin, and the browser
    gets a readable message instead of a bare 'Internal Server Error'."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return _JSONResponse(status_code=500, content={"detail": "সার্ভারে একটি সমস্যা হয়েছে। একটু পরে আবার চেষ্টা করুন।"})


# ── CORS ── must be registered immediately after app creation, before routers
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count", "X-Total-Capped"],
)


def run_workflow_jobs() -> None:
    """AI Agent background sends (claimed in the DB, so one worker per run)."""
    from .workflows import engine as wf_engine

    try:
        wf_engine.process_queued_runs()
        _db = SessionLocal()
        try:
            wf_engine.expire_old_actions(_db)
        finally:
            _db.close()
    except Exception:  # pragma: no cover
        logger.exception("Workflow job failed")


def check_due_reminders() -> None:
    db = SessionLocal()
    try:
        due_reminders = (
            db.query(models.AgentReminder)
            .filter(
                models.AgentReminder.remind_at <= bd_now(),
                models.AgentReminder.is_sent.is_(False),
            )
            .all()
        )
        for reminder in due_reminders:
            # every worker process runs this job: claim the reminder atomically
            # so only one of them sends the notification
            claimed = (
                db.query(models.AgentReminder)
                .filter(models.AgentReminder.id == reminder.id, models.AgentReminder.is_sent.is_(False))
                .update({models.AgentReminder.is_sent: True}, synchronize_session=False)
            )
            db.commit()
            if not claimed:
                continue
            create_notification(
                db,
                reminder.user_id,
                reminder.message,
                "reminder",
                "/admin/tasks",
            )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to process due agent reminders")
    finally:
        db.close()


NEW_ACCOUNT_VALIDATION_HOURS = 72
# Unlimited validation time for new accounts (they are never auto-deleted).
NEW_ACCOUNT_EXPIRY_ENABLED = False


def expire_stale_new_accounts() -> None:
    """A self-registered account that hasn't joined any group within 72 hours
    is auto-deleted — group membership is required for the account to become
    real. Super Admins and anyone already in a group are never touched."""
    db = SessionLocal()
    try:
        cutoff = bd_now() - timedelta(hours=NEW_ACCOUNT_VALIDATION_HOURS)
        candidates = (
            db.query(models.User)
            .filter(
                models.User.is_super_admin.isnot(True),
                models.User.role == "new_user",
                models.User.created_at < cutoff,
            )
            .all()
        )
        for user in candidates:
            has_group = (
                db.query(models.GroupMember).filter(models.GroupMember.user_id == user.id).first()
                is not None
            )
            if has_group:
                continue
            try:
                db.delete(user)
                db.commit()
                logger.info("Deleted unvalidated account %s (no group after 72h)", user.id)
            except Exception:
                db.rollback()
                logger.exception("Failed to auto-expire account %s", user.id)
    finally:
        db.close()


def prewarm_stats() -> None:
    """Keep the heavy aggregates warm so no person ever waits for the first
    computation: the global dashboard, leaderboard, team points and workload.
    (Each value is computed at most once per interval across all workers.)"""
    from .routers import dashboard, performance, tasks as tasks_router

    db = SessionLocal()
    try:
        admin = db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True)).first()
        for job in (
            lambda: performance.leaderboard("monthly", None, None, db),
            lambda: performance.leaderboard("daily", None, None, db),
            lambda: tasks_router.executive_workload(db),
            lambda: performance.points_summary("daily", None, None, None, db, admin) if admin else None,
            lambda: dashboard.overview(None, db=db, current_user=admin) if admin else None,
        ):
            try:
                job()
            except Exception:
                db.rollback()
                logger.exception("Stats prewarm step failed")
    finally:
        db.close()


def run_email_outbox() -> None:
    """Registration / payment emails that are due (after a restart or a failed try)."""
    from . import email_outbox
    try:
        email_outbox.process_due()
    except Exception:  # pragma: no cover
        logger.exception("Email outbox job failed")


def purge_revoked_tokens() -> None:
    """Logged-out tokens only need remembering until they would expire."""
    db = SessionLocal()
    try:
        db.query(models.RevokedToken).filter(models.RevokedToken.expires_at < bd_now()).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Revoked-token purge failed")
    finally:
        db.close()


@app.on_event("startup")
def on_startup() -> None:
    if settings.auto_initialize_database:
        initialize_database()
    # Production uses Alembic for schema management and deliberately disables
    # the legacy initializer. Admin bootstrapping is a separate, idempotent
    # startup responsibility and must therefore not be gated by that flag.
    _seed_initial_admin()
    try:  # our own PBX (asterisk service): its sync token in the shared pbx_link volume — nothing to type
        from . import pbx_manager

        pbx_manager.ensure_local_token()
    except Exception:  # noqa: BLE001 - the PBX must never stop the app from starting
        logger.exception("PBX token file could not be written")
    try:
        from sqlalchemy.exc import IntegrityError

        _db = SessionLocal()
        try:
            seed_roles(_db)
            from .stages import drop_legacy_new_stage
            drop_legacy_new_stage(_db)
        except IntegrityError:
            # several workers start at once: another one seeded first — fine
            _db.rollback()
        finally:
            _db.close()
    except Exception:  # pragma: no cover - roles table may not exist before migration
        logger.exception("Role seeding skipped")
    try:
        # built-in data: the contact list, the books, the website links and the shipped Q&A are always in the database
        from sqlalchemy.exc import IntegrityError

        from . import builtin_data

        _db = SessionLocal()
        try:
            seeded = builtin_data.seed(_db)
            if any(v.get("added") or v.get("created") or v.get("qa") or v.get("rows") for v in seeded.values()):
                logger.info("Built-in data seeded: %s", seeded)
            import threading

            from . import site_library  # the website library's search index, built before the first guest needs it

            threading.Thread(target=site_library.warm, daemon=True, name="site-library-warm").start()
        except IntegrityError:
            _db.rollback()  # another worker seeded at the same moment
        finally:
            _db.close()
    except Exception:  # pragma: no cover - tables may not exist before migration
        logger.exception("Built-in data seeding skipped")
    try:
        from .workflows.templates import seed_templates
        from sqlalchemy.exc import IntegrityError

        _db = SessionLocal()
        try:
            seed_templates(_db)
        except IntegrityError:
            _db.rollback()  # another worker seeded them at the same moment
        finally:
            _db.close()
    except Exception:  # pragma: no cover - table may not exist before migration
        logger.exception("Workflow template seeding skipped")
    try:
        from . import vault
        if vault.enabled():
            _db = SessionLocal()
            try:
                n = vault.encrypt_existing(_db)
                if n:
                    logger.info("Encrypted %s secret setting(s) at rest", n)
            finally:
                _db.close()
        elif settings.environment == "production":
            logger.warning("VAULT_MASTER_KEY is not set: secret settings are stored unencrypted")
    except Exception:  # pragma: no cover
        logger.exception("Secret encryption skipped")
    if not scheduler.running:
        scheduler.add_job(
            check_due_reminders,
            "interval",
            minutes=1,
            id="check_due_reminders",
            replace_existing=True,
        )
        # New accounts no longer expire: the 72-hour auto-delete is switched off
        # (NEW_ACCOUNT_EXPIRY_ENABLED = False), so an account without a group stays
        # valid for an unlimited time until a group admin adds it.
        if NEW_ACCOUNT_EXPIRY_ENABLED:
            scheduler.add_job(
                expire_stale_new_accounts,
                "interval",
                minutes=30,
                id="expire_stale_new_accounts",
                replace_existing=True,
            )
        scheduler.add_job(
            run_workflow_jobs,
            "interval",
            seconds=10,
            id="workflow_runs",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import report_reminders as _report_reminders

        # daily report not submitted → a reminder at the set times, then the list to group reviewers;
        # right after 12:00am: yesterday's report auto-submitted (worked) or absent (report_autosubmit.py)
        scheduler.add_job(
            _report_reminders.run_job,
            "interval",
            minutes=1,
            id="daily_report_reminders",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import reminder_automations as _reminder_automations

        scheduler.add_job(
            _reminder_automations.run_due,
            "interval",
            minutes=1,
            id="reminder_automations",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import insights as _insights

        scheduler.add_job(
            _insights.run_sla_job,
            "interval",
            minutes=10,  # বিশ্লেষণ: a guest waiting longer than the set minutes → bell alert (switch in its settings)
            id="insights_sla",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import guest_progress as _guest_progress

        scheduler.add_job(
            _guest_progress.run_reminder_job,
            "interval",
            minutes=30,  # বিশ্লেষণ → অগ্রগতি: once a day — guests not in the suggested program, next sessions, NPS links
            id="guest_progress_reminders",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            _insights.run_weekly_job,
            "interval",
            minutes=30,  # বিশ্লেষণ: the weekly summary once a week on the set day / hour
            id="insights_weekly",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        # chat, group chat and notices are kept for ever (no 90-day purge any more): only a person deletes them
        scheduler.add_job(
            _activity_journal.run_job,
            "interval",
            minutes=15,  # দৈনিক পরিবর্তন: a finished day's summary, then old journal rows → archive (never deleted)
            id="activity_journal",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(seconds=60),
        )
        scheduler.add_job(
            resource_usage.publish_container_cpu_usage,
            "interval",
            seconds=1,
            id="publish_container_cpu_usage",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        if settings.stats_cache_seconds > 0:
            scheduler.add_job(
                prewarm_stats,
                "interval",
                minutes=2,
                id="prewarm_stats",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                next_run_time=datetime.now(models.BD_TZ) + timedelta(seconds=20),
            )
        scheduler.add_job(
            run_email_outbox,
            "interval",
            minutes=1,
            id="email_outbox",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import payment_followup as _payment_followup

        scheduler.add_job(
            _payment_followup.run_job,
            "interval",
            minutes=10,  # paid but the answer never came → confirmed; never paid → the seat is free again
            id="payment_followup",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import social_comments as _social_comments

        from . import social_bot as _social_bot

        scheduler.add_job(
            _social_bot.reply_overdue,
            "interval",
            seconds=30,
            id="social_reply_overdue",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            _social_comments.poll_recent,
            "interval",
            minutes=5,  # fallback for the Page's "feed" webhook; every 20 s used up Meta's hourly limit
            id="social_comment_poll",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import social_posts as _social_posts

        scheduler.add_job(
            _social_posts.poll_posts,
            "interval",
            minutes=15,  # Social Inbox → পোস্ট: the latest posts, their numbers and views
            id="social_post_sync",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(seconds=45),
        )
        from . import social_lead_ads as _lead_ads, social_page_insights as _page_insights, social_reviews as _reviews

        scheduler.add_job(
            _page_insights.run_job,
            "interval",
            hours=6,  # Social Inbox → পেজ ইনসাইট: Page / Instagram numbers per day
            id="social_page_insights",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(minutes=3),
        )
        scheduler.add_job(
            _reviews.run_job,
            "interval",
            minutes=30,  # Social Inbox → রিভিউ: new Page reviews (the webhook brings them at once when subscribed)
            id="social_reviews",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(minutes=4),
        )
        scheduler.add_job(
            _lead_ads.run_job,
            "interval",
            minutes=30,  # Facebook Lead Ads → অতিথি লিড (leads whose webhook was missed)
            id="social_lead_ads",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(minutes=5),
        )
        from . import program_sheet as _program_sheet

        scheduler.add_job(
            _program_sheet.run_sync,
            "interval",
            hours=6,  # the permanent program list: new / changed / finished programs from the event site
            id="program_sheet_sync",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(seconds=90),
        )
        scheduler.add_job(
            _program_sheet.run_tidy,
            "interval",
            minutes=30,  # a program whose date has passed leaves the list soon after midnight (no network)
            id="program_sheet_tidy",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(minutes=3),
        )
        from . import builtin_data as _builtin_data

        scheduler.add_job(
            _builtin_data.run_sync,
            "interval",
            hours=24,  # contact list, books, website links: refreshed from quantummethod.org.bd (when auto-update is on)
            id="builtin_data_sync",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(seconds=150),
        )
        from . import social_semantic as _social_semantic

        scheduler.add_job(
            _social_semantic.run_index,
            "interval",
            minutes=2,  # the inbox AI's semantic search: embed new / changed knowledge (nothing while it is off)
            id="ai_semantic_index",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import meili as _meili

        scheduler.add_job(
            _meili.run_index,
            "interval",
            minutes=2,  # Meilisearch: new / changed knowledge into the search engine (nothing when it is not set up)
            id="meili_index",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(models.BD_TZ) + timedelta(seconds=60),
        )
        from . import social_post_ai as _social_post_ai
        from . import youtube_ai as _youtube_ai

        scheduler.add_job(
            _youtube_ai.run_job,
            "interval",
            minutes=3,  # ইনবক্স → পোস্ট → YouTube: AI replies to new comments (does nothing while its switch is off)
            id="youtube_ai",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

        scheduler.add_job(
            _social_post_ai.run_pending,
            "interval",
            seconds=30,  # Social Inbox → পোস্ট: the AI comment agent (does nothing while it is off)
            id="social_post_ai",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import notify_lists as _notify_lists

        scheduler.add_job(
            _notify_lists.run_checks,
            "interval",
            minutes=10,  # Social Inbox → জানানোর তালিকা: new knowledge about a topic guests wait for (each topic every check_minutes)
            id="notify_lists_check",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import social_optin as _social_optin

        scheduler.add_job(
            _social_optin.run_job,
            "interval",
            minutes=30,  # Social Inbox: a guest's news permission whose time ran out is asked again (chat open)
            id="social_optin_renew",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import hermes_agent as _hermes_agent

        scheduler.add_job(
            _hermes_agent.scheduled_report,
            "interval",
            minutes=5,  # Hermes এজেন্ট → দৈনিক রিপোর্ট: once a day after the set BD time (nothing while it is off)
            id="hermes_daily_report",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import video_library as _video_library

        scheduler.add_job(
            _video_library.scheduled,
            "interval",
            hours=2,  # ভিডিও লাইব্রেরি: new videos from the team's channel / playlist / video links
            next_run_time=datetime.now(models.BD_TZ) + timedelta(minutes=5),
            id="video_library",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import topic_docs as _topic_docs

        scheduler.add_job(
            _topic_docs.scheduled,
            "interval",
            minutes=15,  # AI-এর টপিক ডকুমেন্ট: backstop — `topic_docs.kick` already starts at once after an unanswered question
            next_run_time=datetime.now(models.BD_TZ) + timedelta(minutes=2),  # not 15 min after every restart
            id="topic_docs",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import knowledge_builder as _knowledge_builder

        scheduler.add_job(
            _knowledge_builder.scheduled,
            "interval",
            minutes=60,  # AI-এর বানানো নলেজ: a pass every `every_hours` (24 by default) while switched on
            id="knowledge_builder",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import chat_compact as _chat_compact

        scheduler.add_job(
            _chat_compact.scheduled,
            "interval",
            minutes=60,  # old guest messages → a summary; does nothing until switched on (Settings → ডেটা কমপ্রেশন)
            id="chat_compact",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import hermes_assist as _hermes_assist

        scheduler.add_job(
            _hermes_assist.scheduled_brief,
            "interval",
            minutes=5,  # Hermes সকালের সারাংশ: once a day after the set BD time, to every staff member with work
            id="hermes_morning_brief",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import hermes_commands as _hermes_commands

        scheduler.add_job(
            _hermes_commands.poll_telegram,
            "interval",
            seconds=5,  # Telegram → Hermes commands (report list people); one worker at a time (advisory lock)
            id="hermes_commands_poll",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        from . import upload_compression as _upload_compression

        scheduler.add_job(
            _upload_compression.run_job,
            "cron",
            hour=2,
            minute=30,  # Settings → ডেটা কমপ্রেশন: old chat / inbox files gzipped (and big photos, when switched on)
            id="data_compression",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            purge_revoked_tokens,
            "interval",
            hours=1,
            id="purge_revoked_tokens",
            replace_existing=True,
        )
        scheduler.add_job(
            rate_limiter.cleanup,
            "interval",
            minutes=10,
            id="rate_limiter_cleanup",
            replace_existing=True,
        )
        _activity_journal.record_release_on_start()  # a new software version → saved with its changed files
        _cpu_meter.wrap_scheduler(scheduler)  # scheduled jobs are measured too
        _cpu_meter.start()
        scheduler.start()


@app.on_event("startup")
async def start_realtime_broker() -> None:
    import anyio

    # never run more request threads than there are DB connections: extra
    # requests wait in line instead of failing with "QueuePool limit reached"
    anyio.to_thread.current_default_thread_limiter().total_tokens = max(8, settings.db_pool_size + settings.db_max_overflow - 5)
    await broker.start()


@app.on_event("shutdown")
def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)


@app.on_event("shutdown")
async def stop_realtime_broker() -> None:
    await broker.stop()


# CORSMiddleware is already registered above (immediately after app creation)

class SafeUploads(StaticFiles):
    """User uploads never run as this site: nosniff + a sandboxing CSP on every
    file, and anything that is not a plain image is downloaded, not rendered."""

    _INLINE = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf", ".mp3", ".m4a", ".wav", ".ogg", ".mp4", ".webm", ".mov"}

    async def get_response(self, path, scope):
        from starlette.exceptions import HTTPException as StarletteHTTPException

        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # an old chat file stored as <name>.gz by Settings → ডেটা কমপ্রেশন: same link, same bytes
            response = await self._compressed(path, scope) if exc.status_code == 404 else None
            if response is None:
                raise
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; media-src 'self'; sandbox"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        ext = os.path.splitext(path)[1].lower()
        if ext not in self._INLINE:
            response.headers["Content-Disposition"] = "attachment"
            response.headers["Content-Type"] = "application/octet-stream"
        return response

    async def _compressed(self, path, scope):
        import anyio
        import mimetypes

        from starlette.responses import FileResponse, Response

        from .upload_compression import GZ_SUFFIX, read_upload

        if scope.get("method") not in ("GET", "HEAD"):
            return None
        full_path, stat_result = await anyio.to_thread.run_sync(self.lookup_path, path + GZ_SUFFIX)
        if not stat_result or not os.path.isfile(full_path):
            return None
        media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        headers = dict(scope.get("headers") or [])
        accepts_gzip = b"gzip" in headers.get(b"accept-encoding", b"").lower()
        if accepts_gzip and b"range" not in headers:
            return FileResponse(full_path, stat_result=stat_result, media_type=media_type,
                                headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        content = await anyio.to_thread.run_sync(read_upload, full_path[: -len(GZ_SUFFIX)])
        return Response(content, media_type=media_type, headers={"Vary": "Accept-Encoding"})


app.mount("/uploads", SafeUploads(directory=settings.upload_dir), name="uploads")
if settings.upload_dir.strip("/") != "uploads":
    # older stored links used /<UPLOAD_DIR>/<file>
    app.mount(f"/{settings.upload_dir.strip('/')}", SafeUploads(directory=settings.upload_dir), name="uploads_legacy")

app.include_router(auth.router)
app.include_router(nav_badges_router.router)
app.include_router(users.router)
app.include_router(projects.router)
app.include_router(insights_router.public_router)  # /api/public/feedback/<token> (program feedback form)
app.include_router(public.router)
app.include_router(tasks.router)
app.include_router(stages_router.router)
app.include_router(claude_connect_router.router)
app.include_router(banners_router.router)
app.include_router(dashboard.router)
app.include_router(customers.router)
app.include_router(customers.fields_router)
app.include_router(followups.router)
app.include_router(reports.router)
app.include_router(notifications.router)
app.include_router(app_settings.router)
app.include_router(app_settings.public_router)
app.include_router(software_feedback.router)
app.include_router(registrations.router)
app.include_router(email_templates.router)
app.include_router(call_logs.router)
app.include_router(pbx_router.router)
app.include_router(call_center_router.router)
app.include_router(call_recents_router.router)
app.include_router(performance.router)
app.include_router(agent.router)
app.include_router(agent_tools_router.router)
app.include_router(suggest_router.router)
app.include_router(realtime.router)
app.include_router(roles.router)
app.include_router(groups.router)
app.include_router(directory.router)
app.include_router(access_grants.router)
app.include_router(chat.router)
app.include_router(resource_usage.router)
app.include_router(data_compression_router.router)
app.include_router(user_fields.router)
app.include_router(super_admins.router)
app.include_router(sheets.router)
app.include_router(program_sheets_router.router)  # program-wise sheets by type (guest Programs tab)
app.include_router(partner_api.rest_router)
app.include_router(partner_api.mcp_router)
app.include_router(partner_api.admin_router)
app.include_router(workflows_router.router)
app.include_router(workflows_router.actions_router)
app.include_router(workflows_router.public_router)
app.include_router(ai_chat_store_router.router)  # AI চ্যাট: history + memory per user
app.include_router(telegram_setup_router.router)  # সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → Telegram bot (before social: /api/social/telegram)
app.include_router(youtube_router.router)  # সোশ্যাল প্ল্যাটফর্ম সংযোগ → YouTube + ইনবক্স → YouTube tab (before social)
app.include_router(notify_lists_router.router)  # Social Inbox → জানানোর তালিকা (/api/social/notify)
app.include_router(social.webhook_router)
app.include_router(social.router)
app.include_router(ai_brain.router)  # before social_agent: /unanswered is the stored list now
app.include_router(social_agent.router)
from .routers import knowledge_builder as knowledge_builder_router  # noqa: E402

app.include_router(knowledge_builder_router.router)  # AI-এর বানানো নলেজ (review)
from .routers import topic_docs as topic_docs_router  # noqa: E402

app.include_router(topic_docs_router.router)  # AI-এর টপিক ডকুমেন্ট
from .routers import ai_training as ai_training_router  # noqa: E402

app.include_router(ai_training_router.router)  # ট্রেন ডেটা (download / upload)
from .routers import video_library as video_library_router  # noqa: E402

app.include_router(video_library_router.router)  # ভিডিও লাইব্রেরি
app.include_router(knowledge_sheets_router.router)  # before /api/knowledge/... catch-alls
app.include_router(knowledge_router.router)
app.include_router(social_comments.router)
app.include_router(social_posts_router.router)  # Social Inbox → পোস্ট
app.include_router(social_meta_router.router)  # Social Inbox: labels, chat buttons, comment filter, Lead Ads, Page insights, reviews
app.include_router(ai_semantic_router.router)  # AI এজেন্ট → অর্থ মিলিয়ে খোঁজা
app.include_router(ai_suggest_router.router)  # রিপ্লাই লেখার সময় AI সাজেশন (ইনবক্স ও কমেন্ট)
app.include_router(demo_data_router.router)  # ডেমো ডেটা যোগ / মুছুন
app.include_router(program_sheet_router.router)  # নলেজ বেস → প্রোগ্রাম তালিকা (নিজে থেকে আপডেট)
from .routers import docs as docs_router  # noqa: E402

app.include_router(docs_router.router)  # সেটিংস → সফটওয়্যার ডকুমেন্টেশন (backend/app/docs/*.md)
app.include_router(social_omni.router)  # Omni Agent bridge (Social Inbox → সেটআপ → Omni Agent)
app.include_router(omni_proxy.router)  # AI এজেন্ট section: Omni Agent pages (proxy)
app.include_router(hermes_agent_router.router)  # AI এজেন্ট → Hermes এজেন্ট (ai-agent/): mode, model proxy, tools, report
app.include_router(social_leads.router)
app.include_router(activity_router.router)  # দৈনিক পরিবর্তন
app.include_router(insights_router.router)  # বিশ্লেষণ
app.include_router(reminder_automations_router.router)
app.include_router(social_profiles.router)
app.include_router(social_export.router)


@app.get("/api/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        logger.exception("Health check failed")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.get("/{path:path}", include_in_schema=False)
def serve_frontend(path: str, request: Request):
    if path == "api" or path.startswith("api/") or path == "uploads" or path.startswith("uploads/"):
        raise HTTPException(status_code=404, detail="Not Found")

    frontend_root = FRONTEND_DIST_DIR.resolve()
    requested_file = (frontend_root / path.lstrip("/")).resolve()
    if not requested_file.is_relative_to(frontend_root):
        raise HTTPException(status_code=404, detail="Not Found")
    if requested_file.is_file():
        return FileResponse(requested_file)

    index_file = frontend_root / "index.html"
    if (not path or "text/html" in request.headers.get("accept", "")) and index_file.is_file():
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="Not Found")
