"""Front-page banners — made in Settings → ব্যানার, shown on the Overview (admins),
My performance (communicators) and the phone Home, plus optional automatic
suggestion banners (running programs, today's follow-ups, leads waiting)."""
import os
import re
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import models, permissions
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..image_utils import prepare_event_image
from ..models import BD_TZ

router = APIRouter(prefix="/api/banners", tags=["banners"])

KINDS = {"event", "notice", "meeting", "achievement", "reminder", "course", "greeting", "tip", "custom"}
BACKGROUNDS = {"ocean", "royal", "sunset", "forest", "rose", "night", "aurora", "mint", "cream", "sky", "gold", "teal"}
AUDIENCES = {"all", "communicators", "admins"}
AUTO_KEY = "banners_auto"
HEX = r"#[0-9a-fA-F]{6}"
# advanced look — key: allowed values (a set), a regex, or an (min, max) number range
STYLE_RULES = {
    "pos_x": {"left", "center", "right"},
    "pos_y": {"top", "middle", "bottom"},
    "title_size": {"sm", "md", "lg", "xl"},
    "text_color": HEX,
    "eyebrow": r".{0,40}",
    "text_width": (40, 100),
    "img_x": (0, 100),
    "img_y": (0, 100),
    "img_zoom": (100, 250),
    "img_blur": (0, 12),
    "overlay_color": {"dark", "light", "brand"},
    "height": {"sm", "md", "lg"},
    "cta_style": {"light", "dark", "outline", "accent"},
    "accent": HEX,
    "icon_size": {"none", "sm", "md", "lg"},
    # free text placement (dragged in the editor): centre of the text block, % of the banner
    "text_x": (0, 100),
    "text_y": (0, 100),
    "text_scale": (50, 250),
    # background photo
    "img_rot": (-180, 180),
    "img_flip_x": {True, False},
    "img_flip_y": {True, False},
    "img_bright": (40, 160),
    "img_contrast": (40, 160),
    "img_sat": (0, 200),
    "img_gray": (0, 100),
    "img_opacity": (10, 100),
}
INTERVAL_KEY = "banners_interval"  # seconds between slides


class BannerIn(BaseModel):
    kind: str = "custom"
    title: str = Field("", max_length=120)
    subtitle: str = Field("", max_length=240)
    cta_label: str = Field("", max_length=40)
    cta_link: str = Field("", max_length=500)
    project_id: Optional[str] = None
    background: str = "ocean"
    image_url: str = Field("", max_length=500)
    overlay: int = Field(45, ge=0, le=85)
    text_theme: str = "light"
    align: str = "left"
    icon: str = Field("ti-speakerphone", max_length=60)
    audience: str = "all"
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    is_active: bool = True
    style: dict = Field(default_factory=dict)


class BannerPatch(BannerIn):
    """Every field optional (exclude_unset decides what changes)."""


class ReorderIn(BaseModel):
    ids: list[int]


class DisplayIn(BaseModel):
    auto: Optional[bool] = None
    interval: Optional[int] = Field(None, ge=2, le=60)


def _require_banner_manager(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    if not permissions.has_perm(db, current_user, "banners.manage"):
        raise HTTPException(status_code=403, detail="ব্যানার পরিচালনার অনুমতি নেই")
    return current_user


def _clean(data: dict) -> dict:
    if "kind" in data and data["kind"] not in KINDS:
        raise HTTPException(status_code=400, detail="ব্যানারের বিষয় সঠিক নয়")
    if "background" in data and data["background"] not in BACKGROUNDS:
        raise HTTPException(status_code=400, detail="ব্যানারের background সঠিক নয়")
    if "audience" in data and data["audience"] not in AUDIENCES:
        raise HTTPException(status_code=400, detail="কারা দেখবে — সঠিক মান দিন")
    if "text_theme" in data and data["text_theme"] not in {"light", "dark"}:
        raise HTTPException(status_code=400, detail="লেখার রং সঠিক নয়")
    if "align" in data and data["align"] not in {"left", "center"}:
        raise HTTPException(status_code=400, detail="সাজানো সঠিক নয়")
    if "icon" in data and data["icon"] and not re.fullmatch(r"ti-[a-z0-9-]+", data["icon"]):
        raise HTTPException(status_code=400, detail="আইকন সঠিক নয়")
    link = (data.get("cta_link") or "").strip()
    if "cta_link" in data:
        if link and not (link.startswith("/") and not link.startswith("//") or re.match(r"^https?://", link, re.I)):
            raise HTTPException(status_code=400, detail="বোতামের লিংক / দিয়ে শুরু হওয়া পাতা বা http(s):// ঠিকানা হতে হবে")
        data["cta_link"] = link
    image = (data.get("image_url") or "").strip()
    if "image_url" in data:
        if image and not (image.startswith("/uploads/") or re.match(r"^https://", image, re.I)):
            raise HTTPException(status_code=400, detail="ছবির ঠিকানা সঠিক নয়")
        data["image_url"] = image
    for key in ("title", "subtitle", "cta_label"):
        if key in data:
            data[key] = (data[key] or "").strip()
    if "style" in data:
        clean_style = {}
        for key, value in (data["style"] or {}).items():
            rule = STYLE_RULES.get(key)
            if rule is None or value in ("", None):
                continue  # unknown or empty keys are dropped
            if isinstance(rule, set) and rule == {True, False}:
                ok = isinstance(value, bool)
            elif isinstance(rule, set):
                ok = value in rule
            elif isinstance(rule, tuple):
                ok = isinstance(value, (int, float)) and rule[0] <= value <= rule[1]
            else:
                ok = isinstance(value, str) and re.fullmatch(rule, value) is not None
            if not ok:
                raise HTTPException(status_code=400, detail=f"ব্যানারের ডিজাইনে ভুল মান: {key}")
            clean_style[key] = value
        data["style"] = clean_style
    if data.get("starts_at") and data.get("ends_at") and data["ends_at"] < data["starts_at"]:
        raise HTTPException(status_code=400, detail="শেষের তারিখ শুরুর আগে হতে পারে না")
    return data


def _out(b: models.Banner) -> dict:
    return {
        "id": b.id, "kind": b.kind, "title": b.title, "subtitle": b.subtitle,
        "cta_label": b.cta_label, "cta_link": b.cta_link, "project_id": b.project_id,
        "background": b.background, "image_url": b.image_url, "overlay": b.overlay,
        "text_theme": b.text_theme, "align": b.align, "icon": b.icon, "audience": b.audience,
        "starts_at": b.starts_at, "ends_at": b.ends_at, "is_active": b.is_active,
        "sort_order": b.sort_order, "auto": False, "style": b.style or {},
    }


def _auto_on(db: Session) -> bool:
    row = db.query(models.AppSetting.value).filter(models.AppSetting.key == AUTO_KEY).scalar()
    return row != "0"


def _interval(db: Session) -> int:
    row = db.query(models.AppSetting.value).filter(models.AppSetting.key == INTERVAL_KEY).scalar()
    try:
        return max(2, min(60, int(row)))
    except (TypeError, ValueError):
        return 6


def _put_setting(db: Session, key: str, value: str, label: str) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        row = models.AppSetting(key=key, label=label, category="other", is_secret=False)
        db.add(row)
    row.value = value


# ── management ────────────────────────────────────────────────────────────


@router.get("")
def list_banners(db: Session = Depends(get_db), current_user: models.User = Depends(_require_banner_manager)):
    rows = db.query(models.Banner).order_by(models.Banner.sort_order, models.Banner.id).all()
    return {"banners": [_out(b) for b in rows], "auto": _auto_on(db), "interval": _interval(db)}


@router.post("")
def create_banner(payload: BannerIn, db: Session = Depends(get_db), current_user: models.User = Depends(_require_banner_manager)):
    data = _clean(payload.model_dump())
    top = db.query(func.max(models.Banner.sort_order)).scalar() or 0
    banner = models.Banner(**data, sort_order=top + 1, created_by=current_user.id)
    db.add(banner)
    db.commit()
    db.refresh(banner)
    return _out(banner)


@router.patch("/{banner_id}")
def update_banner(banner_id: int, payload: BannerPatch, db: Session = Depends(get_db), current_user: models.User = Depends(_require_banner_manager)):
    banner = db.get(models.Banner, banner_id)
    if banner is None:
        raise HTTPException(status_code=404, detail="ব্যানার পাওয়া যায়নি")
    for key, value in _clean(payload.model_dump(exclude_unset=True)).items():
        setattr(banner, key, value)
    db.commit()
    db.refresh(banner)
    return _out(banner)


@router.delete("/{banner_id}")
def delete_banner(banner_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(_require_banner_manager)):
    banner = db.get(models.Banner, banner_id)
    if banner is not None:
        db.delete(banner)
        db.commit()
    return {"ok": True}


@router.post("/reorder")
def reorder_banners(payload: ReorderIn, db: Session = Depends(get_db), current_user: models.User = Depends(_require_banner_manager)):
    for position, banner_id in enumerate(payload.ids):
        db.query(models.Banner).filter(models.Banner.id == banner_id).update({"sort_order": position})
    db.commit()
    return {"ok": True}


@router.put("/settings")
def set_display(payload: DisplayIn, db: Session = Depends(get_db), current_user: models.User = Depends(_require_banner_manager)):
    if payload.auto is not None:
        _put_setting(db, AUTO_KEY, "1" if payload.auto else "0", "Automatic banners")
    if payload.interval is not None:
        _put_setting(db, INTERVAL_KEY, str(payload.interval), "Banner slide time (seconds)")
    db.commit()
    return {"auto": _auto_on(db), "interval": _interval(db)}


@router.get("/display")
def display_settings(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """How the front pages play the banners (slide time)."""
    return {"interval": _interval(db)}


@router.post("/image")
async def upload_banner_image(file: UploadFile = File(...), current_user: models.User = Depends(_require_banner_manager)):
    content, ext = prepare_event_image(await file.read(), max_bytes=20 * 1024 * 1024, max_side=2400)
    os.makedirs(settings.upload_dir, exist_ok=True)
    name = f"banner_{uuid.uuid4().hex[:12]}{ext}"
    with open(os.path.join(settings.upload_dir, name), "wb") as out:
        out.write(content)
    return {"url": f"/uploads/{name}"}


# ── what one person sees now ────────────────────────────────────────────


def _is_admin_like(db: Session, user: models.User) -> bool:
    return bool(user.is_super_admin or permissions.is_legacy_admin(user)
                or permissions.has_perm(db, user, "dashboard.view") or permissions.has_perm(db, user, "tasks.assign"))


def _program_facts(db: Session, project: models.Project) -> dict:
    count = db.query(func.count(models.Registration.id)).filter(models.Registration.project_id == project.id).scalar() or 0
    date = project.display_date or (project.event_date.strftime("%d %b %Y") if project.event_date else "")
    return {"program": project.name, "date": date, "place": project.place or "", "count": f"{count:,}"}


def _fill(text: str, facts: dict) -> str:
    for key, value in facts.items():
        text = text.replace("{" + key + "}", str(value))
    return re.sub(r"\s*·\s*(·\s*)+", " · ", text).strip(" ·")


@router.get("/active")
def active_banners(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    admin_like = _is_admin_like(db, current_user)
    audiences = ["all", "admins" if admin_like else "communicators"]
    can_events = permissions.has_perm(db, current_user, "events.view") or permissions.has_perm(db, current_user, "events.create")
    out = []
    rows = (
        db.query(models.Banner)
        .filter(models.Banner.is_active.is_(True), models.Banner.audience.in_(audiences),
                or_(models.Banner.starts_at.is_(None), models.Banner.starts_at <= now),
                or_(models.Banner.ends_at.is_(None), models.Banner.ends_at >= now))
        .order_by(models.Banner.sort_order, models.Banner.id)
        .all()
    )
    for b in rows:
        item = _out(b)
        if b.project_id:
            project = db.get(models.Project, b.project_id)
            if project is None or not permissions.project_visible(db, current_user, project):
                continue
            facts = _program_facts(db, project)
            item["title"], item["subtitle"] = _fill(b.title, facts), _fill(b.subtitle, facts)
            if not item["cta_link"]:
                item["cta_link"] = f"/admin/projects/{project.id}" if can_events else f"/?{project.id}"
        out.append(item)

    if _auto_on(db):
        out.extend(_suggestions(db, current_user, admin_like, can_events, now, skip={b.project_id for b in rows if b.project_id}))
    return out


def _suggestions(db: Session, user: models.User, admin_like: bool, can_events: bool, now: datetime, skip: set) -> list[dict]:
    items: list[dict] = []

    def auto(key, **fields):
        base = {"id": f"auto-{key}", "kind": "custom", "subtitle": "", "cta_label": "দেখুন", "cta_link": "",
                "project_id": None, "background": "ocean", "image_url": "", "overlay": 45, "text_theme": "light",
                "align": "left", "icon": "ti-sparkles", "audience": "all", "auto": True, "style": {}}
        base.update(fields)
        items.append(base)

    # programs running now: upcoming or today, nearest first
    if can_events:
        projects = (
            db.query(models.Project)
            .filter(models.Project.published.is_(True), models.Project.event_date.is_not(None),
                    models.Project.event_date >= now - timedelta(days=1))
            .order_by(models.Project.event_date)
            .limit(6)
            .all()
        )
        shown = 0
        for project in projects:
            if project.id in skip or not permissions.project_visible(db, user, project):
                continue
            facts = _program_facts(db, project)
            days = (project.event_date.date() - now.date()).days
            when = "আজ" if days <= 0 else ("আগামীকাল" if days == 1 else f"আর {days} দিন বাকি")
            auto(f"program-{project.id}", kind="event", project_id=project.id,
                 title=f"রেজিস্ট্রেশন চলছে: {facts['program']}",
                 subtitle=_fill(f"{when} · {facts['date']} · {facts['place']} · {facts['count']} জন রেজিস্ট্রেশন করেছেন", {}),
                 cta_label="বিস্তারিত", cta_link=f"/admin/projects/{project.id}",
                 background="sunset" if days <= 3 else "ocean", icon="ti-calendar-event")
            shown += 1
            if shown >= 2:
                break

    if permissions.has_perm(db, user, "tasks.view"):
        tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        due = db.query(func.count(models.Task.id)).filter(
            models.Task.assigned_to == user.id, models.Task.status == "pending",
            models.Task.followup_id.is_not(None), models.Task.due_date < tomorrow,
        ).scalar() or 0
        if due:
            auto("followups", kind="reminder", title=f"আজ আপনার {due:,} টি ফলোআপ আছে",
                 subtitle="সময়মতো কল করে ফলোআপ সম্পন্ন করুন", cta_label="ফলোআপ দেখুন",
                 cta_link="/admin/tasks?tab=followups", background="teal", icon="ti-phone-calling")

    if admin_like and permissions.has_perm(db, user, "tasks.assign"):
        from .tasks import _visible_tasks_query

        waiting = _visible_tasks_query(db, user).filter(
            models.Task.assigned_to.is_(None), models.Task.status == "pending", models.Task.followup_id.is_(None),
        ).count()
        if waiting:
            auto("leads", kind="reminder", title=f"{waiting:,} টি নতুন লিড এসাইনের অপেক্ষায়",
                 subtitle="বাণীবাহকদের মধ্যে ভাগ করে দিন", cta_label="এসাইন করুন",
                 cta_link="/admin/tasks?tab=unassigned", background="royal", icon="ti-users-group")
    return items
