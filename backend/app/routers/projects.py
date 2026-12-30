import os
import re
import uuid

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from typing import Optional

from sqlalchemy import String, cast as sql_cast, func
from sqlalchemy.orm import Session

from .. import contact_keys, event_share, models, schemas, sslcommerz
from ..models import BD_TZ
from ..auth import get_current_user, require_admin, require_event_create_access, require_permission
from ..config import settings
from ..database import get_db
from ..paging import keyset_page, set_total
from ..search_text import registration_search
from .. import counters, permissions, registration_device_review
from ..permissions import require_admin_or_perm, require_perm
from ..email_defaults import DEFAULT_REGISTRATION_EMAIL_HTML, DEFAULT_REGISTRATION_EMAIL_SUBJECT
from ..image_utils import prepare_event_image, upload_public_url, validate_image_upload

router = APIRouter(prefix="/api/projects", tags=["projects"])

PROFESSION_OPTIONS = ["Student", "Teacher", "Doctor", "Engineer", "Lawyer", "Officer", "Police", "Banker", "Scientist", "Accountant", "Artist", "Journalist", "Businessman", "Housewife", "Retiree", "Other"]


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or uuid.uuid4().hex[:8]


def _unique_slug(db: Session, base: str) -> str:
    slug = base
    i = 2
    while db.query(models.Project).filter(models.Project.slug == slug).first() is not None:
        slug = f"{base}-{i}"
        i += 1
    return slug


def _registration_counts(db: Session, ids: list[str]) -> dict[str, int]:
    return counters.totals(db, ids)


def _link_click_counts(db: Session, ids: list[str]) -> dict[str, int]:
    if not ids:
        return {}
    return {
        project_id: int(count)
        for project_id, count in (
            db.query(models.ProjectLinkClick.project_id, func.count(models.ProjectLinkClick.id))
            .filter(models.ProjectLinkClick.project_id.in_(ids))
            .group_by(models.ProjectLinkClick.project_id)
            .all()
        )
    }


def _device_review_counts(db: Session, ids: list[str]) -> dict[str, int]:
    if not ids:
        return {}
    return {
        project_id: int(count)
        for project_id, count in (
            db.query(models.Registration.project_id, func.count(models.Registration.id))
            .filter(
                models.Registration.project_id.in_(ids),
                models.Registration.device_review_pending.is_(True),
            )
            .group_by(models.Registration.project_id)
            .all()
        )
    }


def _group_names(db: Session, ids: set[str]) -> dict[str, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {g.id: g.name for g in db.query(models.Group.id, models.Group.name).filter(models.Group.id.in_(ids)).all()}


def _to_out(db: Session, p: models.Project, count: int | None = None, group_name: str | None = None,
            viewer: models.User | None = None, unique_link_clicks: int | None = None,
            pending_review_count: int | None = None) -> schemas.ProjectOut:
    ecard_url = (
        p.ecard_image_remote_url
        or upload_public_url(p.ecard_image_path)
    )
    if count is None:
        count = int(p.registration_total or 0)
    if unique_link_clicks is None:
        unique_link_clicks = int(
            db.query(func.count(models.ProjectLinkClick.id))
            .filter(models.ProjectLinkClick.project_id == p.id)
            .scalar()
            or 0
        )
    if group_name is None and p.group_id:
        group_name = _group_names(db, {p.group_id}).get(p.group_id, "")
    if pending_review_count is None:
        pending_review_count = int(
            db.query(func.count(models.Registration.id))
            .filter(
                models.Registration.project_id == p.id,
                models.Registration.device_review_pending.is_(True),
            )
            .scalar()
            or 0
        )
    return schemas.ProjectOut(
        id=p.id,
        name=p.name,
        group_id=p.group_id,
        group_name=group_name,
        slug=p.slug,
        published=p.published,
        title_part1=p.title_part1,
        title_part2=p.title_part2,
        place=p.place,
        event_date=p.event_date,
        display_date=p.display_date,
        display_time=p.display_time,
        home_registration_instruction=p.home_registration_instruction or "",
        registration_instruction=p.registration_instruction,
        max_registrations=p.max_registrations,
        registrations_count=count,
        device_review_pending_count=pending_review_count,
        unique_link_clicks=unique_link_clicks,
        ecard_image_url=ecard_url,
        ecard_image_remote_url=p.ecard_image_remote_url or "",
        created_at=p.created_at,
        updated_at=p.updated_at,
        enable_payment=bool(p.enable_payment),
        payment_amount=int(p.payment_amount or 0),
        auto_email_on_registration=bool(p.auto_email_on_registration),
        auto_email_on_payment=bool(p.auto_email_on_payment),
        email_template_registration=p.email_template_registration or "",
        registration_email_subject=p.registration_email_subject or DEFAULT_REGISTRATION_EMAIL_SUBJECT,
        registration_email_html=p.registration_email_html or DEFAULT_REGISTRATION_EMAIL_HTML,
        registration_email_cc_enabled=bool(p.registration_email_cc_enabled),
        registration_email_cc_list=list(p.registration_email_cc_list or []),
        email_template_payment=p.email_template_payment or "",
        helpline_number=p.helpline_number or "",
        share_token=(event_share.sign(
            p.id,
            not permissions.has_project_perm(db, viewer, p, "events.lead_links"),
            viewer.id,
        ) if viewer else ""),
        published_at=p.published_at,
        is_running=is_running(p),
        my_extra_permissions=sorted(permissions.project_extra_permissions(db, viewer, p.id)) if viewer else [],
    )


def is_running(p: models.Project) -> bool:
    """"Running" = published and still taking registrations (the program date
    has not passed — the same rule as the public form)."""
    if not p.published:
        return False
    event_time = p.event_date.replace(tzinfo=None) if p.event_date and p.event_date.tzinfo else p.event_date
    return event_time is None or event_time >= datetime.now(BD_TZ).replace(tzinfo=None)


def require_project_visible(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is not None and not permissions.project_visible(db, current_user, project):
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    return current_user


def _get_or_404(db: Session, project_id: str) -> models.Project:
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    return project


@router.get("", response_model=list[schemas.ProjectOut])
def list_projects(
    group_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Global events for everyone with event access + the events of the
    user's own groups. `group_id=global` → only global, `group_id=<id>` →
    only that group's."""
    q = db.query(models.Project)
    if permissions.has_perm(db, current_user, "events.view") or permissions.has_perm(db, current_user, "events.create"):
        q = permissions.scope_projects(q, db, current_user)
    else:
        allowed_ids = [
            p.project_id
            for p in db.query(models.ProjectPermission)
            .filter(models.ProjectPermission.user_id == current_user.id, models.ProjectPermission.can_view.is_(True))
            .all()
        ]
        if not allowed_ids:
            return []
        q = permissions.scope_projects(q.filter(models.Project.id.in_(allowed_ids)), db, current_user)
    # Communicators only see events that guests can still register for.
    open_only = permissions.open_programs_clause(db, current_user)
    if open_only is not None:
        q = q.filter(open_only)
    if group_id == "global":
        q = q.filter(models.Project.group_id.is_(None))
    elif group_id:
        q = q.filter(models.Project.group_id == group_id)
    projects = q.order_by(models.Project.created_at.desc()).all()
    counts = _registration_counts(db, [p.id for p in projects])
    link_click_counts = _link_click_counts(db, [p.id for p in projects])
    device_review_counts = _device_review_counts(db, [p.id for p in projects])
    names = _group_names(db, {p.group_id for p in projects if p.group_id})
    return [
        _to_out(db, p, counts.get(p.id, 0), names.get(p.group_id or "", None), current_user,
                link_click_counts.get(p.id, 0), device_review_counts.get(p.id, 0))
        for p in projects
    ]


@router.get("/create-options")
def create_options(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Where this user may create events: global and/or which groups."""
    groups = permissions.event_create_groups(db, current_user)
    q = db.query(models.Group).filter(models.Group.is_active.is_(True))
    if groups is not None:
        q = q.filter(models.Group.id.in_(groups)) if groups else q.filter(False)
    return {
        "can_create_global": permissions.can_create_event(db, current_user, None),
        "groups": [{"id": g.id, "name": g.name} for g in q.order_by(models.Group.name).all()],
    }


@router.get("/contributors")
def program_contributors(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Who added how many entries to each program the user can see:
    registrations that came in through a staff member's share link (or an
    import) and programs added to guest profiles by hand.
    → {project_id: {"total": n, "users": [{user_id, name, count}]}}"""
    if not (permissions.has_perm(db, current_user, "events.view") or permissions.has_perm(db, current_user, "events.create")):
        raise HTTPException(status_code=403, detail="প্রোগ্রাম দেখার অনুমতি আপনার নেই")
    visible = permissions.scope_projects(db.query(models.Project.id), db, current_user)
    counts: dict[str, dict[str, int]] = {}
    for project_id, user_id, n in (
        db.query(models.Registration.project_id, models.Registration.entered_by, func.count(models.Registration.id))
        .filter(models.Registration.entered_by.is_not(None), models.Registration.project_id.in_(visible))
        .group_by(models.Registration.project_id, models.Registration.entered_by)
        .all()
    ):
        bucket = counts.setdefault(project_id, {})
        bucket[user_id] = bucket.get(user_id, 0) + int(n)
    for project_id, user_id, n in (
        db.query(models.GuestProgramEntry.project_id, models.GuestProgramEntry.created_by, func.count(models.GuestProgramEntry.id))
        .filter(models.GuestProgramEntry.project_id.is_not(None), models.GuestProgramEntry.created_by.is_not(None),
                models.GuestProgramEntry.project_id.in_(visible))
        .group_by(models.GuestProgramEntry.project_id, models.GuestProgramEntry.created_by)
        .all()
    ):
        bucket = counts.setdefault(project_id, {})
        bucket[user_id] = bucket.get(user_id, 0) + int(n)
    user_ids = {uid for bucket in counts.values() for uid in bucket}
    names = {u.id: u.name for u in db.query(models.User.id, models.User.name).filter(models.User.id.in_(user_ids)).all()} if user_ids else {}
    return {
        project_id: {
            "total": sum(bucket.values()),
            "users": sorted(
                ({"user_id": uid, "name": names.get(uid, "অজানা ইউজার"), "count": n} for uid, n in bucket.items()),
                key=lambda item: (-item["count"], item["name"]),
            ),
        }
        for project_id, bucket in counts.items()
    }


@router.post("/payment-gateway/test", dependencies=[Depends(require_perm("settings.manage"))])
def payment_gateway_test(db: Session = Depends(get_db)):
    """Opens a real 10 BDT test session with the saved SSLCommerz credentials."""
    return sslcommerz.test_connection(db)


@router.post("", response_model=schemas.ProjectOut)
def create_project(
    payload: schemas.ProjectCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_event_create_access),
):
    group_id = (payload.group_id or "").strip() or None
    if group_id and db.query(models.Group).filter(models.Group.id == group_id).first() is None:
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    if not permissions.can_create_event(db, current_user, group_id):
        raise HTTPException(
            status_code=403,
            detail="এই গ্রুপে প্রোগ্রাম তৈরির অনুমতি নেই" if group_id else "সবার জন্য (global) প্রোগ্রাম শুধু সুপার এডমিন / এডমিন তৈরি করতে পারবেন — একটি গ্রুপ নির্বাচন করুন",
        )
    slug = _unique_slug(db, _slugify(payload.name))
    # pre-filled with the helpline of the latest event that has one (editable)
    helpline = (
        db.query(models.Project.helpline_number)
        .filter(models.Project.helpline_number != "")
        .order_by(models.Project.created_at.desc())
        .limit(1)
        .scalar()
    ) or contact_keys.DEFAULT_HELPLINE
    project = models.Project(name=payload.name, slug=slug, group_id=group_id, helpline_number=helpline)
    db.add(project)
    db.commit()
    db.refresh(project)

    # Seed the default field set used by the original registration form
    defaults = [
        ("full_name", "Full Name / পূর্ণ নাম", "text", "আপনার পূর্ণ নাম লিখুন", True, []),
        ("mobile", "Phone Number / ফোন নাম্বার", "tel", "01XXXXXXXXX", True, []),
        ("email", "Email / ইমেইল", "email", "example@email.com", False, []),
        ("date_of_birth", "Date of Birth / জন্ম তারিখ", "date", "", False, []),
        ("profession", "Profession / পেশা", "select", "পেশা নির্বাচন করুন", False, PROFESSION_OPTIONS),
        ("location", "Present Location / বর্তমান অবস্থান", "text", "আপনার বর্তমান অবস্থান লিখুন", False, []),
        ("remark", "Remark / মন্তব্য", "textarea", "আপনার মন্তব্য লিখুন", False, []),
    ]
    for i, (key, label, ftype, placeholder, required, options) in enumerate(defaults):
        db.add(
            models.FormField(
                project_id=project.id,
                key=key,
                label=label,
                type=ftype,
                placeholder=placeholder,
                required=required,
                options=options,
                position=i,
            )
        )
    db.commit()
    db.refresh(project)
    if current_user.role != "admin":
        db.add(models.ProjectPermission(
            user_id=current_user.id,
            project_id=project.id,
            can_view=True,
            can_view_registrations=True,
            can_edit_event=True,
            can_edit_fields=True,
            can_publish=True,
            can_export=True,
            can_manage_tasks=True,
        ))
        db.commit()
    return _to_out(db, project, viewer=current_user)


@router.get("/payment-gateway/status")
def payment_gateway_status(db: Session = Depends(get_db), _user: models.User = Depends(get_current_user)):
    """Lets the event Settings tab warn when payment is enabled but SSLCommerz
    Store ID / Password are not configured yet."""
    from .. import sslcommerz

    store_id, store_password, is_sandbox = sslcommerz.get_credentials(db)
    return {"configured": bool(store_id and store_password), "sandbox": bool(is_sandbox)}


@router.get("/{project_id}", response_model=schemas.ProjectOut, dependencies=[Depends(require_permission("can_view"))])
def get_project(project_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    project = _get_or_404(db, project_id)
    is_admin_account = permissions.has_perm(db, current_user, "events.view_unpublished")
    event_time = project.event_date.replace(tzinfo=None) if project.event_date and project.event_date.tzinfo else project.event_date
    if not is_admin_account and (not project.published or (event_time is not None and event_time < datetime.now(BD_TZ).replace(tzinfo=None))):
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    return _to_out(db, project, viewer=current_user)


@router.post("/{project_id}/short-link", dependencies=[Depends(require_permission("can_view"))])
def project_short_link(project_id: str, mode: str = "", db: Session = Depends(get_db),
                       current_user: models.User = Depends(get_current_user)):
    """The viewer's short registration link for this program: {"code": "Ab3xK9"} →
    <site>/s/Ab3xK9. One code per program, person and kind (reused), carrying the
    same share attribution as the long ?q=…&via=… link.

    mode (admins choose when copying):
      ads        — for an ad / post: every form filled becomes a new lead (task list)
      individual — sent to one guest: the program is added to that guest's profile,
                   no lead task
    Without lead-assigning rights it is always "individual" (as before)."""
    import secrets
    import string

    project = _get_or_404(db, project_id)
    can_make_leads = permissions.has_project_perm(db, current_user, project, "events.lead_links")
    if mode not in ("ads", "individual"):
        mode = "ads" if can_make_leads else "individual"
    if not can_make_leads:
        mode = "individual"
    suppress = mode == "individual"
    row = db.query(models.ShortLink).filter_by(project_id=project.id, created_by=current_user.id,
                                               suppress_lead_task=suppress).first()
    if row is None:
        alphabet = string.ascii_letters + string.digits
        for _ in range(20):
            code = "".join(secrets.choice(alphabet) for _ in range(6))
            if db.get(models.ShortLink, code) is None:
                break
        row = models.ShortLink(code=code, project_id=project.id, created_by=current_user.id, suppress_lead_task=suppress)
        db.add(row)
        db.commit()
    return {"code": row.code, "mode": mode, "can_choose": can_make_leads}


@router.patch("/{project_id}/rename", response_model=schemas.ProjectOut, dependencies=[Depends(require_permission("can_edit_event"))])
def rename_project(project_id: str, payload: schemas.ProjectRename, db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)
    name = " ".join((payload.name or "").split())[:200]
    if not name:
        raise HTTPException(status_code=400, detail="প্রোগ্রামের নাম খালি রাখা যাবে না")
    project.name = name
    db.commit()
    db.refresh(project)
    return _to_out(db, project)


@router.patch("/{project_id}/group", response_model=schemas.ProjectOut, dependencies=[Depends(require_permission("can_edit_event"))])
def change_project_group(
    project_id: str,
    payload: schemas.ProjectGroupUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Move an event between global and a group (or group → group)."""
    project = _get_or_404(db, project_id)
    target = (payload.group_id or "").strip() or None
    if target and db.query(models.Group).filter(models.Group.id == target).first() is None:
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    if not permissions.can_create_event(db, current_user, target):
        raise HTTPException(status_code=403, detail="এই গ্রুপে প্রোগ্রাম রাখার অনুমতি নেই")
    if project.group_id and not permissions.can_create_event(db, current_user, project.group_id):
        raise HTTPException(status_code=403, detail="এই প্রোগ্রামের গ্রুপ পরিবর্তনের অনুমতি নেই")
    project.group_id = target
    db.commit()
    db.refresh(project)
    return _to_out(db, project)


@router.patch(
    "/{project_id}/event",
    response_model=schemas.ProjectOut,
    dependencies=[Depends(require_permission("can_edit_event"))],
)
def update_event(project_id: str, payload: schemas.ProjectEventUpdate, db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)
    # Partial update: only the fields the client actually sent are changed, so the
    # Event tab and the Settings tab (payment, email automation) can autosave
    # independently without overwriting each other with stale copies.
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    db.commit()
    db.refresh(project)
    return _to_out(db, project)


@router.patch(
    "/{project_id}/publish",
    response_model=schemas.ProjectOut,
    dependencies=[Depends(require_permission("can_publish"))],
)
def toggle_publish(project_id: str, db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)
    project.published = not project.published
    if project.published:
        project.published_at = datetime.now(BD_TZ)  # the program list shows the publish date
    db.commit()
    db.refresh(project)
    return _to_out(db, project)


def _refuse_if_paid(db: Session, *where) -> None:
    """Money that arrived keeps its record: a paid registration (or its program) cannot be deleted."""
    if db.query(models.Payment.id).filter(models.Payment.status == "success", *where).first() is not None:
        raise HTTPException(status_code=409, detail="পেমেন্ট সফল হওয়া রেজিস্ট্রেশন মোছা যায় না — টাকার হিসাব হারিয়ে যাবে।")


@router.delete("/{project_id}", dependencies=[Depends(require_admin_or_perm("events.delete")), Depends(require_project_visible)])
def delete_project(project_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    project = _get_or_404(db, project_id)
    # a group's program: the role / extra IN THAT group must allow deleting (an admin of group A who is a
    # plain member of group B cannot delete B's programs) — same rule as editing / publishing
    if project.group_id and not permissions.is_legacy_admin(current_user) and not (
            permissions.has_group_perm(db, current_user, project.group_id, "events.delete")
            or "events.delete" in permissions.project_extra_permissions(db, current_user, project.id)):
        raise HTTPException(status_code=403, detail="এই প্রোগ্রাম মোছার অনুমতি আপনার নেই")
    _refuse_if_paid(db, models.Payment.project_id == project.id)
    for registration in project.registrations:
        exists = db.query(models.ArchivedLead).filter(
            models.ArchivedLead.original_registration_id == registration.id
        ).first()
        if exists is None:
            db.add(models.ArchivedLead(
                original_registration_id=registration.id,
                reg_id=registration.reg_id or "",
                event_id=project.id,
                event_name=project.name,
                customer_id=registration.customer_id,
                data=dict(registration.data or {}),
                registered_at=registration.created_at,
            ))
    db.flush()
    if project.ecard_image_path:
        path = os.path.join(settings.upload_dir, os.path.basename(project.ecard_image_path))
        if os.path.exists(path):
            os.remove(path)
    db.delete(project)
    db.commit()
    return {"ok": True}


@router.post(
    "/{project_id}/ecard",
    response_model=schemas.ProjectOut,
    dependencies=[Depends(require_permission("can_edit_event"))],
)
async def upload_ecard(project_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)
    content, ext = prepare_event_image(await file.read())

    os.makedirs(settings.upload_dir, exist_ok=True)
    filename = f"{project_id}-{uuid.uuid4().hex[:8]}{ext}"
    dest = os.path.join(settings.upload_dir, filename)
    with open(dest, "wb") as f:
        f.write(content)

    if project.ecard_image_path:
        old_path = os.path.join(settings.upload_dir, os.path.basename(project.ecard_image_path))
        if os.path.exists(old_path):
            os.remove(old_path)

    project.ecard_image_path = f"uploads/{filename}"
    project.ecard_image_remote_url = None
    db.commit()
    db.refresh(project)
    return _to_out(db, project)


@router.delete(
    "/{project_id}/ecard",
    response_model=schemas.ProjectOut,
    dependencies=[Depends(require_permission("can_edit_event"))],
)
def remove_ecard(project_id: str, db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)
    if project.ecard_image_path:
        path = os.path.join(settings.upload_dir, os.path.basename(project.ecard_image_path))
        if os.path.exists(path):
            os.remove(path)
        project.ecard_image_path = None
    project.ecard_image_remote_url = None
    db.commit()
    db.refresh(project)
    return _to_out(db, project)


# ── Form fields ──


@router.get(
    "/{project_id}/fields",
    response_model=list[schemas.FormFieldOut],
    dependencies=[Depends(require_permission("can_view"))],
)
def list_fields(project_id: str, db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)
    return project.form_fields


@router.put(
    "/{project_id}/fields",
    response_model=list[schemas.FormFieldOut],
    dependencies=[Depends(require_permission("can_edit_fields"))],
)
def replace_fields(project_id: str, fields: list[schemas.FormFieldIn], db: Session = Depends(get_db)):
    project = _get_or_404(db, project_id)

    keys = [f.key for f in fields]
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=400, detail="একই ফিল্ড key দুইবার দেওয়া যাবে না")

    db.query(models.FormField).filter(models.FormField.project_id == project_id).delete()
    for i, f in enumerate(fields):
        db.add(
            models.FormField(
                project_id=project_id,
                key=f.key,
                label=f.label,
                type=f.type,
                placeholder=f.placeholder,
                required=f.required,
                options=f.options,
                position=i,
            )
        )
    db.commit()
    project = _get_or_404(db, project_id)
    return project.form_fields


# ── Registrations ──


@router.get(
    "/{project_id}/registrations",
    response_model=list[schemas.RegistrationOut],
    dependencies=[Depends(require_permission("can_view_registrations"))],
)
def list_registrations(
    project_id: str,
    response: Response,
    q: str = "",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    device_review_pending: Optional[bool] = None,
    limit: int = Query(30, ge=1, le=1000),
    cursor: Optional[str] = None,
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """One page of an event's registrations (X-Total-Count = filtered total)."""
    _get_or_404(db, project_id)
    query = db.query(models.Registration).filter(models.Registration.project_id == project_id)
    if device_review_pending is not None:
        query = query.filter(models.Registration.device_review_pending.is_(device_review_pending))
    if q.strip():
        query = query.filter(registration_search(models.Registration, q))
    if date_from:
        query = query.filter(models.Registration.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(models.Registration.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    if not cursor:  # total only with page 1
        set_total(response, query, capped=True)
    regs = keyset_page(query, response, (models.Registration.created_at, models.Registration.id), desc=True, limit=limit, cursor=cursor, offset=offset)
    latest: dict[int, models.Payment] = {}
    if regs:
        for pay in (
            db.query(models.Payment)
            .filter(models.Payment.registration_id.in_([r.id for r in regs]))
            .order_by(models.Payment.id.asc())
            .all()
        ):
            latest[pay.registration_id] = pay  # newest attempt wins
    device_colors, device_serials = registration_device_review.device_group_context(db, project_id)
    sender_ids = {r.entered_by for r in regs if r.entered_by}
    senders = {u.id: u.name for u in db.query(models.User.id, models.User.name).filter(models.User.id.in_(sender_ids)).all()} if sender_ids else {}
    out = []
    for reg in regs:
        item = schemas.RegistrationOut.model_validate(reg)
        item.entered_by_name = senders.get(reg.entered_by, "") if reg.entered_by else ""
        item.device_group_color = device_colors.get(reg.device_id)
        if reg.device_review_pending:
            item.device_group_serials = device_serials.get(reg.device_id, [])
        pay = latest.get(reg.id)
        if pay is not None:
            item.payment_status = pay.status
            item.payment = {
                "tran_id": pay.tran_id,
                "status": pay.status,
                "amount": pay.amount,
                "card_type": pay.card_type or "",
                "bank_tran_id": pay.bank_tran_id or "",
                "updated_at": pay.updated_at.isoformat() if pay.updated_at else None,
            }
        out.append(item)
    return out


@router.post("/{project_id}/registrations/{registration_id}/device-review/confirm")
def confirm_device_registration(
    project_id: str,
    registration_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    project = _get_or_404(db, project_id)
    if not permissions.can_edit_registrations(db, current_user, project):
        raise HTTPException(status_code=403, detail="রেজিস্ট্রেশন অনুমোদনের অনুমতি আপনার নেই")
    reg = db.query(models.Registration).filter(
        models.Registration.project_id == project_id,
        models.Registration.id == registration_id,
    ).first()
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    if not reg.device_id:
        raise HTTPException(status_code=400, detail="এই রেজিস্ট্রেশনের ডিভাইস শনাক্ত করা যায়নি")

    from . import public as public_router

    with public_router._duplicate_guard(db, project.id, f"device:{reg.device_id}"):
        db.refresh(reg)
        approval = db.get(models.RegistrationDeviceApproval, (project.id, reg.device_id))
        if not reg.device_review_pending and approval is None:
            raise HTTPException(status_code=409, detail="এই রেজিস্ট্রেশনটি অনুমতির অপেক্ষায় নেই")

        if approval is None:
            db.add(models.RegistrationDeviceApproval(
                project_id=project.id,
                device_id=reg.device_id,
                approved_by=current_user.id,
            ))
        pending_regs = db.query(models.Registration).filter(
            models.Registration.project_id == project.id,
            models.Registration.device_id == reg.device_id,
            models.Registration.device_review_pending.is_(True),
        ).all()
        for pending_reg in pending_regs:
            pending_reg.device_review_pending = False
            if not project.enable_payment or int(project.payment_amount or 0) <= 0:
                customer = db.get(models.Customer, pending_reg.customer_id) if pending_reg.customer_id else None
                public_router._promote_to_lead(db, project, pending_reg, customer)
        db.commit()
        db.refresh(reg)
    return {
        "ok": True,
        "device_review_pending": False,
        "complete": bool(reg.complete),
        "confirmed_registrations": len(pending_regs),
    }


@router.post("/{project_id}/registrations/{registration_id}/device-review/deny")
def deny_device_registration(
    project_id: str,
    registration_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    project = _get_or_404(db, project_id)
    if not permissions.can_edit_registrations(db, current_user, project):
        raise HTTPException(status_code=403, detail="রেজিস্ট্রেশন প্রত্যাখ্যানের অনুমতি আপনার নেই")
    reg = db.query(models.Registration).filter(
        models.Registration.project_id == project_id,
        models.Registration.id == registration_id,
    ).first()
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    if not reg.device_id:
        raise HTTPException(status_code=400, detail="এই রেজিস্ট্রেশনের ডিভাইস শনাক্ত করা যায়নি")

    from . import public as public_router

    with public_router._duplicate_guard(db, project.id, f"device:{reg.device_id}"):
        db.refresh(reg)
        approval = db.get(models.RegistrationDeviceApproval, (project.id, reg.device_id))
        if approval is not None:
            raise HTTPException(status_code=409, detail="এই ডিভাইসের অনুমতি ইতিমধ্যে নিশ্চিত হয়েছে")
        if not reg.device_review_pending:
            raise HTTPException(status_code=409, detail="এই রেজিস্ট্রেশনটি অনুমতির অপেক্ষায় নেই")
        for task in db.query(models.Task).filter(models.Task.registration_id == reg.id).all():
            db.delete(task)
        counters.give_back(db, reg)
        db.delete(reg)
        db.commit()
    return {"ok": True, "removed": True}


MAX_REGISTRATION_VALUE = 4000


@router.patch(
    "/{project_id}/registrations/{registration_id}",
    response_model=schemas.RegistrationOut,
    dependencies=[Depends(require_permission("can_view_registrations"))],
)
def update_registration(
    project_id: str,
    registration_id: int,
    payload: schemas.RegistrationEdit,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Edit a registration's answers from Programs → Registrations (sheets are
    read-only). Only the form answers change — Reg ID, date and payment stay —
    and the linked guest profile follows the core contact fields."""
    project = _get_or_404(db, project_id)
    if not permissions.can_edit_registrations(db, current_user, project):
        raise HTTPException(status_code=403, detail="রেজিস্ট্রেশন সম্পাদনার অনুমতি আপনার নেই")
    reg = (
        db.query(models.Registration)
        .filter(models.Registration.project_id == project_id, models.Registration.id == registration_id)
        .first()
    )
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    if not payload.data:
        raise HTTPException(status_code=400, detail="কোনো পরিবর্তন নেই")
    field_types = {f.key: f.type for f in project.form_fields}
    data = dict(reg.data or {})
    for raw_key, value in payload.data.items():
        key = str(raw_key).strip()
        if not key or len(key) > 80:
            raise HTTPException(status_code=400, detail="ঘরের নাম ঠিক নয়")
        if isinstance(value, (dict, list)):
            raise HTTPException(status_code=400, detail="শুধু লেখা বা সংখ্যা রাখা যাবে")
        text = "" if value is None else str(value).strip()
        if len(text) > MAX_REGISTRATION_VALUE:
            raise HTTPException(status_code=400, detail=f"একটি ঘরে সর্বোচ্চ {MAX_REGISTRATION_VALUE} অক্ষর")
        kind = field_types.get(key, "")
        if text and (kind == "tel" or key == "mobile") and not contact_keys.valid_phone(text):
            raise HTTPException(status_code=400, detail=contact_keys.PHONE_HINT)
        if text and (kind == "email" or key == "email") and not contact_keys.valid_email(text):
            raise HTTPException(status_code=400, detail=contact_keys.EMAIL_HINT)
        data[key] = text
    reg.data = data  # reassign so SQLAlchemy notices the JSON change
    if reg.customer_id:
        customer = db.get(models.Customer, reg.customer_id)
        if customer is not None:
            for key in ("full_name", "email", "location", "profession"):
                if key in payload.data and str(payload.data[key] or "").strip():
                    setattr(customer, key, str(payload.data[key]).strip())
    db.commit()
    db.refresh(reg)
    return schemas.RegistrationOut.model_validate(reg)


@router.post(
    "/{project_id}/registrations/{registration_id}/verify-payment",
    dependencies=[Depends(require_permission("can_view_registrations"))],
)
def reverify_payment(project_id: str, registration_id: int, db: Session = Depends(get_db)):
    """Admin "re-check with SSLCommerz" for a registration whose payment
    looks pending/failed although the guest says they paid."""
    from . import public as public_router

    reg = (
        db.query(models.Registration)
        .filter(models.Registration.project_id == project_id, models.Registration.id == registration_id)
        .first()
    )
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    payment = public_router._latest_payment(db, reg.id)
    if payment is None:
        raise HTTPException(status_code=404, detail="এই রেজিস্ট্রেশনের কোনো পেমেন্ট নেই")
    if payment.status != "success":
        if not sslcommerz.get_credentials(db)[0]:
            raise HTTPException(status_code=400, detail="SSLCommerz Store ID/Password সেট করা নেই")
        public_router._reconcile_payment(db, payment)
        db.refresh(payment)
    return {"status": payment.status, "tran_id": payment.tran_id, "amount": payment.amount}


@router.delete(
    "/{project_id}/registrations/{registration_id}",
    dependencies=[Depends(require_permission("can_view_registrations"))],
)
def delete_registration(
    project_id: str,
    registration_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not permissions.can_edit_registrations(db, current_user, _get_or_404(db, project_id)):
        raise HTTPException(status_code=403, detail="রেজিস্ট্রেশন মোছার অনুমতি আপনার নেই")
    reg = (
        db.query(models.Registration)
        .filter(models.Registration.project_id == project_id, models.Registration.id == registration_id)
        .first()
    )
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    _refuse_if_paid(db, models.Payment.registration_id == reg.id)
    # its lead task goes with it (the FK cascade is not enforced on SQLite, and a
    # reused id would otherwise hand the old task to the next registration)
    for task in db.query(models.Task).filter(models.Task.registration_id == reg.id).all():
        db.delete(task)
    counters.give_back(db, reg)
    db.delete(reg)
    db.commit()
    return {"ok": True}
