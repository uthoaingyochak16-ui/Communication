import threading
from ..image_utils import upload_public_url
from contextlib import contextmanager
import uuid
from datetime import datetime, timedelta
from typing import Any
from html import escape
import re
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import contact_keys, counters, email_outbox, event_share, lead_routing, models, registration_proof, schemas, sslcommerz, stages
from ..models import BD_TZ
from ..config import settings
from ..rate_limit import rate_limiter
from ..database import get_db
from ..email_defaults import (
    DEFAULT_PAYMENT_EMAIL_HTML,
    DEFAULT_PAYMENT_EMAIL_SUBJECT,
    DEFAULT_REGISTRATION_EMAIL_HTML,
    DEFAULT_REGISTRATION_EMAIL_SUBJECT,
)
router = APIRouter(prefix="/api/public", tags=["public"])


def _record_link_click(db: Session, project_id: str, device_id: str) -> None:
    """Save one anonymous program visit per browser/device."""
    device_id = re.sub(r"[^A-Za-z0-9_-]", "", str(device_id or ""))[:80]
    if not device_id:
        return
    already_counted = (
        db.query(models.ProjectLinkClick.id)
        .filter(models.ProjectLinkClick.project_id == project_id,
                models.ProjectLinkClick.device_id == device_id)
        .first()
    )
    if already_counted is None:
        db.add(models.ProjectLinkClick(project_id=project_id, device_id=device_id))
        db.commit()


@router.get("/s/{code}")
def resolve_short_link(code: str, db: Session = Depends(get_db)):
    """/s/<code> → which program to open and the share token for attribution."""
    row = db.get(models.ShortLink, (code or "")[:16])
    if row is None:
        raise HTTPException(status_code=404, detail="লিংকটি পাওয়া যায়নি")
    from .. import event_share

    return {"project_id": row.project_id,
            "share_token": event_share.sign(row.project_id, bool(row.suppress_lead_task), row.created_by)}
email_executor = ThreadPoolExecutor(max_workers=5, thread_name_prefix="registration-email")


def _find_project(db: Session, project_ref: str) -> models.Project:
    project = (
        db.query(models.Project)
        .filter((models.Project.id == project_ref) | (models.Project.slug == project_ref))
        .first()
    )
    if project is None:
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    return project


def _registration_count(db: Session, project_id: str) -> int:
    return counters.totals(db, [project_id]).get(project_id, 0)


def _ensure_registration_open(project: models.Project) -> None:
    event_time = project.event_date.replace(tzinfo=None) if project.event_date and project.event_date.tzinfo else project.event_date
    if event_time is not None and event_time < datetime.now(BD_TZ).replace(tzinfo=None):
        raise HTTPException(status_code=403, detail="এই প্রোগ্রামের রেজিস্ট্রেশনের সময় শেষ হয়েছে")


def _staff_preview(request: Request, db: Session, project: models.Project) -> bool:
    """A logged-in person who may see this event can preview its draft."""
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return False
    from ..auth import get_user_from_token
    from .. import permissions as _perms
    try:
        user = get_user_from_token(header.split(" ", 1)[1].strip(), db)
    except HTTPException:
        return False
    return _perms.has_perm(db, user, "events.view") and _perms.project_visible(db, user, project)


@router.get("/config/{project_ref}", response_model=schemas.PublicConfigOut)
def get_public_config(project_ref: str, request: Request, device_id: str = "", db: Session = Depends(get_db)):
    project = _find_project(db, project_ref)
    if not project.published and not _staff_preview(request, db, project):
        # a draft is not public: same answer as a wrong link
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    _record_link_click(db, project.id, device_id)
    ecard_url = (
        project.ecard_image_remote_url
        or upload_public_url(project.ecard_image_path)
    )
    return schemas.PublicConfigOut(
        project_id=project.id,
        name=project.name,
        published=bool(project.published),
        title_part1=project.title_part1 or "",
        title_part2=project.title_part2 or "",
        place=project.place or "",
        event_date=project.event_date,
        display_date=project.display_date or "",
        display_time=project.display_time or "",
        home_registration_instruction=project.home_registration_instruction or "",
        registration_instruction=project.registration_instruction or "",
        max_registrations=project.max_registrations,
        registrations_count=_registration_count(db, project.id),
        ecard_image_url=ecard_url,
        form_fields=list(project.form_fields),
        enable_payment=bool(project.enable_payment),
        payment_amount=int(project.payment_amount or 0),
        helpline_number=_helpline(project),
    )


def _helpline(project: models.Project) -> str:
    return project.helpline_number or contact_keys.DEFAULT_HELPLINE


def _find_or_create_customer(db: Session, data: dict[str, Any], labels: dict[str, str] | None = None) -> models.Customer | None:
    """The guest for this form / lead (any of their numbers / e-mails), or a
    new one — and everything the form told us is added to the profile
    (guest_contacts.enrich: extra phones / e-mails, other answers)."""
    from .. import guest_contacts

    customer = _find_or_create_customer_core(db, data)
    if customer is not None:
        guest_contacts.enrich(db, customer, data, labels)
    return customer


def _find_or_create_customer_core(db: Session, data: dict[str, Any]) -> models.Customer | None:
    mobile = str(data.get("mobile") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    full_name = str(data.get("full_name") or "").strip()

    if not mobile and not email:
        return None

    # never a second guest record: normalized phone first, then e-mail
    customer = lead_routing.find_guest(db, mobile, email)

    def stable_value(*keys: str):
        normalized = {
            "".join(character for character in str(key).lower() if character.isalnum()): value
            for key, value in data.items()
            if value not in (None, "")
        }
        for key in keys:
            value = normalized.get("".join(character for character in key.lower() if character.isalnum()))
            if value not in (None, ""):
                return value
        return ""

    location = stable_value("location", "address", "present_address", "ঠিকানা")
    profession = stable_value("profession", "occupation", "পেশা")
    age_value = stable_value("age", "client_age", "বয়স", "বয়স")
    date_of_birth = stable_value("date_of_birth", "dob", "birth_date", "জন্ম তারিখ")
    try:
        age = int(float(str(age_value).strip())) if age_value not in (None, "") else None
    except (TypeError, ValueError):
        age = None

    if customer is not None:
        if full_name and not customer.full_name:
            customer.full_name = full_name
        if mobile and not customer.mobile:
            customer.mobile = mobile
        if email and not customer.email:
            customer.email = email
        if location and not customer.location:
            customer.location = str(location)
        if profession and not customer.profession:
            customer.profession = str(profession)
        if age is not None and customer.age is None:
            customer.age = age
        if date_of_birth and not (customer.extra_data or {}).get("date_of_birth"):
            customer.extra_data = {**(customer.extra_data or {}), "date_of_birth": date_of_birth}
        return customer

    customer = models.Customer(
        full_name=full_name,
        mobile=mobile,
        email=email,
        stage=stages.NEW_STAGE,
        location=str(location or ""),
        profession=str(profession or ""),
        age=age,
        extra_data={"date_of_birth": date_of_birth} if date_of_birth else {},
    )
    db.add(customer)
    db.flush()  # get customer.id without committing yet
    return customer


# A complete registration blocks the same guest (phone or e-mail) from
# registering for the same event again for this long.
DUPLICATE_WINDOW = timedelta(days=7)  # default; the Super Admin's value is in entry_limits
# one device (browser) may register at most this many people for the same program; other programs are not affected
DEVICE_LIMIT_PER_PROGRAM = 3  # default; the Super Admin's value is in entry_limits


SEATS_FULL = "দুঃখিত, রেজিস্ট্রেশনের নির্ধারিত সংখ্যা পূর্ণ হয়ে গেছে।"


def _limits(db: Session) -> dict:
    from .. import entry_limits

    return entry_limits.load(db)


_dup_locks: dict[str, threading.Lock] = {}
_dup_locks_guard = threading.Lock()


@contextmanager
def _duplicate_guard(db: Session, project_id, key: str):
    """Serialises submissions of the same device (or phone) for the same
    event, so a double tap / two tabs / a retry racing the first request can
    never both insert. In-process lock + a PostgreSQL advisory lock (held
    until the transaction commits) for several workers / servers."""
    if not key:
        yield
        return
    lock_key = f"{project_id}:{key}"
    with _dup_locks_guard:
        lock = _dup_locks.setdefault(lock_key, threading.Lock())
        if len(_dup_locks) > 5000:
            for k in list(_dup_locks)[:1000]:
                if not _dup_locks[k].locked():
                    _dup_locks.pop(k, None)
    with lock:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            from sqlalchemy import text as _text
            db.execute(_text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": "reg:" + lock_key})
        yield


def _recent_complete_registrations(
    db: Session, project_id: str, mobile_key: str, email_key: str,
) -> list[models.Registration]:
    """This event's complete registrations of the last 7 days with this phone
    or e-mail (normalized) — index lookups on (project_id, key)."""
    conditions = []
    if mobile_key:
        conditions.append(models.Registration.mobile_key == mobile_key)
    if email_key:
        conditions.append(models.Registration.email_key == email_key)
    if not conditions:
        return []
    since = (datetime.now(BD_TZ) - timedelta(days=_limits(db)["reg_duplicate_days"])).replace(tzinfo=None)
    return (
        db.query(models.Registration)
        .filter(
            models.Registration.project_id == project_id,
            models.Registration.complete.is_(True),
            models.Registration.created_at >= since,
            or_(*conditions),
        )
        .order_by(models.Registration.created_at.desc())
        .limit(5)
        .all()
    )


def _device_registration_count(db: Session, project_id: str, device_id: str) -> int:
    """How many complete registrations this device (browser) already made for this program."""
    if not device_id:
        return 0
    return (
        db.query(models.Registration.id)
        .filter(models.Registration.project_id == project_id, models.Registration.device_id == device_id,
                models.Registration.complete.is_(True))
        .count()
    )


def _device_registration_approval(db: Session, project_id: str, device_id: str) -> bool:
    if not device_id:
        return False
    return db.query(models.RegistrationDeviceApproval.project_id).filter(
        models.RegistrationDeviceApproval.project_id == project_id,
        models.RegistrationDeviceApproval.device_id == device_id,
    ).first() is not None


def _pending_device_registration(db: Session, project_id: str, device_id: str) -> models.Registration | None:
    if not device_id:
        return None
    return db.query(models.Registration).filter(
        models.Registration.project_id == project_id,
        models.Registration.device_id == device_id,
        models.Registration.device_review_pending.is_(True),
    ).order_by(models.Registration.id.desc()).first()


def _device_review_notice(db: Session, project: models.Project) -> dict:
    return {
        "code": "device_review_pending",
        "message": f"এই ডিভাইসের সীমার পরের রেজিস্ট্রেশনটি অনুমতির অপেক্ষায় আছে। অনুমতি না হওয়া পর্যন্ত এই প্রোগ্রামে আর জমা দেওয়া যাবে না।",
        "helpline": _helpline(project),
        "limit": _limits(db)["reg_device_limit"],
    }


def _latest_incomplete_registration(
    db: Session, project_id: str, device_id: str, mobile_key: str, email_key: str,
) -> models.Registration | None:
    """This guest's newest unpaid registration for this event (same browser,
    phone or e-mail) — a new submission replaces it instead of adding a row."""
    conditions = []
    if device_id:
        conditions.append(models.Registration.device_id == device_id)
    if mobile_key:
        conditions.append(models.Registration.mobile_key == mobile_key)
    if email_key:
        conditions.append(models.Registration.email_key == email_key)
    if not conditions:
        return None
    return (
        db.query(models.Registration)
        .filter(models.Registration.project_id == project_id, models.Registration.complete.is_(False), or_(*conditions))
        .order_by(models.Registration.id.desc())
        .first()
    )


def _mask_phone(value: object) -> str:
    digits = re.sub(r"\D", "", str(value or "").translate(contact_keys.BN_DIGITS))
    return f"{digits[:3]}{'*' * max(len(digits) - 6, 0)}{digits[-3:]}" if len(digits) > 6 else "***"


def _mask_email(value: object) -> str:
    local, _, domain = str(value or "").strip().partition("@")
    return f"{local[:1]}***@{domain}" if local and domain else ""


def _duplicate_notice(db: Session, project: models.Project, matches: list[models.Registration], mobile_key: str, email_key: str) -> dict:
    """What the guest sees instead of a second registration. Earlier entries
    are listed only when BOTH the phone and the e-mail typed match them, so
    nobody learns another person's details from one known number."""
    own = [
        r for r in matches
        if mobile_key and email_key and r.mobile_key == mobile_key and r.email_key == email_key
    ]
    return {
        "code": "duplicate_registration",
        "message": f"আপনি গত {_limits(db)['reg_duplicate_days']} দিনের মধ্যে এই প্রোগ্রামে ইতিমধ্যে রেজিস্ট্রেশন করেছেন। আবার রেজিস্ট্রেশন করার প্রয়োজন নেই। "
                   "কোনো তথ্য পরিবর্তন করতে চাইলে হেল্পলাইনে যোগাযোগ করুন।",
        "helpline": _helpline(project),
        "registrations": [
            {
                "reg_id": r.reg_id,
                "full_name": str((r.data or {}).get("full_name") or ""),
                "mobile": _mask_phone((r.data or {}).get("mobile")),
                "email": _mask_email((r.data or {}).get("email")),
                "registered_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in own
        ],
    }


def _promote_to_lead(db: Session, project: models.Project, registration: models.Registration,
                     customer: models.Customer | None) -> None:
    """The registration is complete: it becomes a lead task and goes through
    the lead check (previous communicator → auto-assign, else New Leads)."""
    registration.complete = True
    if registration.suppress_lead_task:
        return
    lead_name = (registration.data or {}).get("full_name") or (customer.full_name if customer else "") or "Unknown"
    title = f"New registration — {lead_name} ({project.name})"
    task = db.query(models.Task).filter(
        models.Task.registration_id == registration.id, models.Task.project_id == project.id,
    ).first()
    if task is not None:  # registered before leads waited for payment
        task.title = title
        task.customer_id = customer.id if customer else None
        return
    task = models.Task(
        title=title,
        description="",
        assigned_to=None,  # empty -> unassigned (DB schema may be non-nullable)
        created_by=None,
        project_id=project.id,
        registration_id=registration.id,
        customer_id=customer.id if customer else None,
    )
    db.add(task)
    db.flush()
    auto_assignee = lead_routing.route_new_lead(
        db, task, customer=customer, mobile=(registration.data or {}).get("mobile"),
        email=(registration.data or {}).get("email"), group_id=project.group_id,
    )
    if auto_assignee is not None:
        from .notifications import notify, task_url
        notify(db, auto_assignee.id, f'নতুন করণীয় স্বয়ংক্রিয়ভাবে এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))


def _latest_payment(db: Session, registration_id: int) -> models.Payment | None:
    return (
        db.query(models.Payment)
        .filter(models.Payment.registration_id == registration_id)
        .order_by(models.Payment.id.desc())
        .first()
    )


@router.post("/registrations/{project_ref}", response_model=schemas.RegistrationOut)
def submit_registration(project_ref: str, payload: schemas.RegistrationCreate, request: Request, db: Session = Depends(get_db)):
    # generous (a whole venue can share one Wi-Fi IP) but stops a script flooding the form
    rate_limiter.check(request, scope="public-registration", limit=settings.public_registration_rate_limit,
                       window_seconds=600)
    project = _find_project(db, project_ref)
    if not project.published:
        raise HTTPException(status_code=403, detail="এই প্রোগ্রামের রেজিস্ট্রেশন এখনো চালু হয়নি")
    _ensure_registration_open(project)
    device_id = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.device_id or ""))[:80]

    fields = project.form_fields
    cleaned: dict[str, Any] = {}
    for field in fields:
        value = payload.data.get(field.key, "")
        if isinstance(value, str) and len(value) > 5000:
            raise HTTPException(status_code=400, detail=f'"{field.label}" অনেক লম্বা')
        if (field.required or field.type == "tel") and not str(value).strip():
            raise HTTPException(status_code=400, detail=f'"{field.label}" ফিল্ডটি আবশ্যক')
        if str(value).strip() and (field.type == "tel" or field.key == "mobile") and not contact_keys.valid_phone(value):
            raise HTTPException(status_code=400, detail=f'"{field.label}" — সঠিক মোবাইল নম্বর দিন (যেমন 01XXXXXXXXX)')
        if str(value).strip() and (field.type == "email" or field.key == "email") and not contact_keys.valid_email(value):
            raise HTTPException(status_code=400, detail=f'"{field.label}" — সঠিক ইমেইল ঠিকানা দিন (যেমন name@example.com)')
        cleaned[field.key] = value

    # one guest (phone, else e-mail, else browser) at a time per event, so two
    # taps / tabs racing each other can never both get through the duplicate check
    guest_key = contact_keys.phone_key(cleaned.get("mobile")) or contact_keys.email_key(cleaned.get("email")) or device_id
    # the device lock too: two numbers sent from one phone at the same moment cannot both pass the per-device limit
    device_lock = f"device:{device_id}" if device_id else ""
    with _duplicate_guard(db, project.id, guest_key), _duplicate_guard(db, project.id, device_lock):
        suppress_lead_task = event_share.suppresses_lead(payload.share_token, project.id)
        entered_by = event_share.shared_by(payload.share_token, project.id)
        if entered_by and db.get(models.User, entered_by) is None:
            entered_by = None  # the link's owner was deleted
        # a link the Social Inbox agent sent in a chat: always a new lead, and the guest is thanked in that chat
        from .. import chat_program_links
        chat_contact_id = chat_program_links.contact_of(payload.share_token, project.id)
        if chat_contact_id is not None and db.get(models.SocialContact, chat_contact_id) is None:
            chat_contact_id = None
        return _save_registration(db, project, cleaned, device_id, request, suppress_lead_task, entered_by,
                                  chat_contact_id=chat_contact_id)


@router.post("/registrations/{project_ref}/check")
def check_registration(project_ref: str, payload: schemas.RegistrationCheck, request: Request, response: Response,
                       db: Session = Depends(get_db)):
    """Instant check while the guest types: format of phone / e-mail and
    whether this guest already registered for this event. Answers only
    yes/no plus the helpline, and lists earlier entries only when phone AND
    e-mail both match (see _duplicate_notice)."""
    # a guest triggers a few checks while typing; a whole venue may share one IP
    rate_limiter.check(request, scope="public-registration-check",
                       limit=settings.public_registration_rate_limit * 10, window_seconds=600)
    response.headers["Cache-Control"] = "no-store"
    project = _find_project(db, project_ref)
    if not project.published:
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    _ensure_registration_open(project)
    mobile_ok = contact_keys.valid_phone(payload.mobile) if payload.mobile.strip() else None
    email_ok = contact_keys.valid_email(payload.email) if payload.email.strip() else None
    mobile_key = contact_keys.phone_key(payload.mobile) if mobile_ok else ""
    email_key = contact_keys.email_key(payload.email) if email_ok else ""
    matches = _recent_complete_registrations(db, project.id, mobile_key, email_key)
    device_id = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.device_id or ""))[:80]
    pending_review = _pending_device_registration(db, project.id, device_id) is not None
    out = {"mobile_valid": mobile_ok, "email_valid": email_ok, "duplicate": bool(matches), "helpline": _helpline(project),
           # At the limit, allow exactly one more submission so staff can review it.
           "device_limit": pending_review, "device_review_pending": pending_review}
    if matches:
        out.update(_duplicate_notice(db, project, matches, mobile_key, email_key))
    if pending_review:
        out["device_notice"] = _device_review_notice(db, project)
    return out


def _save_registration(db: Session, project, cleaned: dict, device_id: str, request: Request,
                       suppress_lead_task: bool = False, entered_by: str | None = None,
                       chat_contact_id: int | None = None):
    mobile_key = contact_keys.phone_key(cleaned.get("mobile"))
    email_key = contact_keys.email_key(cleaned.get("email"))

    # Already registered (complete) for this event in the last 7 days → no
    # second entry; the form shows the guest an alert with the helpline.
    matches = _recent_complete_registrations(db, project.id, mobile_key, email_key)
    if matches:
        raise HTTPException(status_code=409, detail=_duplicate_notice(db, project, matches, mobile_key, email_key))

    pending_review = _pending_device_registration(db, project.id, device_id)
    if pending_review is not None:
        raise HTTPException(status_code=409, detail=_device_review_notice(db, project))
    device_approved = _device_registration_approval(db, project.id, device_id)
    needs_device_review = bool(
        device_id
        and not device_approved
        and _device_registration_count(db, project.id, device_id) >= _limits(db)["reg_device_limit"]
    )

    # An earlier unpaid entry of this guest is replaced by this submission.
    existing = None if needs_device_review else _latest_incomplete_registration(db, project.id, device_id, mobile_key, email_key)
    if existing is not None:
        for pay in db.query(models.Payment).filter(
            models.Payment.registration_id == existing.id, models.Payment.status == "pending",
        ).all():
            _reconcile_payment(db, pay)  # maybe it was paid after all
        db.refresh(existing, with_for_update=True)  # payment_followup must not give its seat back meanwhile
        if existing.complete:
            raise HTTPException(status_code=409, detail=_duplicate_notice(db, project, [existing], mobile_key, email_key))

    customer = _find_or_create_customer(db, cleaned, {f.key: f.label for f in project.form_fields})
    if customer is not None:
        from .. import permissions as _perms
        _perms.link_customer(db, customer.id, project.group_id)  # this event's group sees the guest

    paid_event = bool(project.enable_payment) and int(project.payment_amount or 0) > 0
    if existing is not None:
        registration = existing
        if registration.status == "expired":  # unpaid too long, its seat was given back: it needs one again
            if not counters.take_seat(db, project.id):
                db.rollback()
                raise HTTPException(status_code=400, detail=SEATS_FULL)
            registration.status = "active"
        registration.data = cleaned
        registration.customer_id = customer.id if customer else None
        registration.device_id = device_id or registration.device_id
        registration.suppress_lead_task = suppress_lead_task
        if entered_by:
            registration.entered_by = entered_by
        registration.created_at = datetime.now(BD_TZ)  # the submission that counts is this one
        registration.program_date = project.event_date
    else:
        if not counters.take_seat(db, project.id):
            db.rollback()
            raise HTTPException(status_code=400, detail=SEATS_FULL)
        from sqlalchemy.exc import IntegrityError

        for attempt in range(5):
            registration = models.Registration(
                project_id=project.id,
                data=cleaned,
                customer_id=customer.id if customer else None,
                device_id=device_id or None,
                device_review_pending=needs_device_review,
                suppress_lead_task=suppress_lead_task,
                program_date=project.event_date,
                entered_by=entered_by,
            )
            try:
                with db.begin_nested():  # savepoint: a reg_id collision only retries this insert
                    db.add(registration)
                    db.flush()  # get registration.id before the task references it
                break
            except IntegrityError:
                if attempt == 4:
                    raise

    if chat_contact_id is not None:
        # tie it to the chat: the agent sees it among this guest's records, and the thank-you goes there
        registration.social_contact_id = chat_contact_id
        registration.guest_id = db.query(models.SocialContact.guest_id).filter(
            models.SocialContact.id == chat_contact_id).scalar()

    if needs_device_review:
        registration.complete = False
    elif paid_event:
        registration.complete = False  # no lead until the payment succeeds (_confirm_payment)
    else:
        _promote_to_lead(db, project, registration, customer)

    db.commit()
    db.refresh(registration)
    replaced = existing is not None
    base_out = {
        "id": registration.id,
        "reg_id": registration.reg_id,
        "verify_sig": registration_proof.sign(registration.reg_id),
        "project_id": registration.project_id,
        "data": registration.data,
        "created_at": registration.created_at,
        "replaced": replaced,
        "complete": bool(registration.complete),
        "device_review_pending": bool(registration.device_review_pending),
    }

    if needs_device_review:
        return {
            **base_out,
            "requires_payment": False,
            "email_sent": False,
            "email_status": "device_review_pending",
        }

    # Payment enabled: registration is recorded, but the confirmation email
    # waits until SSLCommerz confirms the payment succeeded. Return a
    # gateway URL for the browser to redirect to instead of sending mail now.
    if paid_event:
        if replaced:  # the earlier attempt's open gateway session is no longer used
            (
                db.query(models.Payment)
                .filter(models.Payment.registration_id == registration.id, models.Payment.status == "pending")
                .update({models.Payment.status: "cancelled"}, synchronize_session=False)
            )
            db.commit()
        try:
            payment_url = _start_payment_session(db, project, registration, customer, request)
        except sslcommerz.SSLCommerzError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {
            **base_out,
            "requires_payment": True,
            "email_sent": False,
            "email_status": "awaiting_payment",
            "payment_url": payment_url,
            "payment_status": "pending",
        }

    email_status = _send_registration_confirmation_email(db, project, customer, registration)

    return {
        **base_out,
        "requires_payment": False,
        "email_sent": False,
        "email_status": email_status,
    }


def _send_registration_confirmation_email(
    db: Session,
    project: models.Project,
    customer: models.Customer | None,
    registration: models.Registration,
    payment: models.Payment | None = None,
) -> str:
    """Fires the registration-confirmation email in the background. Used both
    for free registrations (immediately) and paid ones (once payment succeeds)."""
    to = _recipient_email(customer, registration)
    if not (project.auto_email_on_registration and to):
        return "not_requested"

    # the ready-made template, unless one of the existing library templates is chosen
    subject, html = DEFAULT_REGISTRATION_EMAIL_SUBJECT, DEFAULT_REGISTRATION_EMAIL_HTML
    if project.email_template_registration:
        try:
            template_id = int(project.email_template_registration)
            template = db.query(models.EmailTemplate).filter(
                models.EmailTemplate.id == template_id
            ).first()
            if template:
                subject = template.subject
                html = template.html_body
        except (ValueError, TypeError):
            pass
    rendered_subject = _render_template(
        subject,
        customer,
        project,
        registration,
        include_registration_details=False,
        payment=payment,
    )
    rendered_html = _render_template(html, customer, project, registration, payment=payment)
    cc_list = (
        list(project.registration_email_cc_list or [])
        if project.registration_email_cc_enabled
        else []
    )
    registration.email_status = "pending"
    registration.email_error = ""
    outbox_id = email_outbox.enqueue(db, registration.id, to, rendered_subject, rendered_html, cc_list)
    db.commit()  # the email is stored with the registration: a restart cannot lose it
    email_outbox.kick(outbox_id)
    return "pending"


def _recipient_email(customer, registration) -> str:
    email = (customer.email if customer else "") or str((registration.data or {}).get("email") or "")
    return email.strip()


def _send_payment_success_email(
    db: Session,
    project: models.Project,
    customer: models.Customer | None,
    registration: models.Registration,
    payment: models.Payment,
) -> str:
    """After a verified payment: sends the "Payment Successful" email when the
    event has "Auto Email — Payment Success" on (its own template, or the
    built-in payment template). Otherwise falls back to the normal registration
    confirmation email (if that automation is on)."""
    to = _recipient_email(customer, registration)
    if not project.auto_email_on_payment:
        return _send_registration_confirmation_email(db, project, customer, registration, payment=payment)
    if not to:
        registration.email_status = "failed"
        registration.email_error = "রেজিস্ট্রেশনে কোনো ইমেইল ঠিকানা নেই"
        db.commit()
        return "failed"

    subject, html = DEFAULT_PAYMENT_EMAIL_SUBJECT, DEFAULT_PAYMENT_EMAIL_HTML
    if project.email_template_payment:
        try:
            template = db.query(models.EmailTemplate).filter(
                models.EmailTemplate.id == int(project.email_template_payment)
            ).first()
            if template:
                subject, html = template.subject, template.html_body
        except (ValueError, TypeError):
            pass
    rendered_subject = _render_template(subject, customer, project, registration, include_registration_details=False, payment=payment)
    rendered_html = _render_template(html, customer, project, registration, payment=payment)
    cc_list = list(project.registration_email_cc_list or []) if project.registration_email_cc_enabled else []
    registration.email_status = "pending"
    registration.email_error = ""
    outbox_id = email_outbox.enqueue(db, registration.id, to, rendered_subject, rendered_html, cc_list)
    db.commit()  # the email is stored with the registration: a restart cannot lose it
    email_outbox.kick(outbox_id)
    return "pending"


# ── SSLCommerz payment ──────────────────────────────────────────────────


def _clean_base(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    return url if re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?$", url) else ""


def _allowed_origins() -> set[str]:
    return {o.rstrip("/") for o in settings.cors_origin_list}


def _payment_bases(db: Session, request: Request | None) -> tuple[str, str]:
    """(api_base, web_base) for this payment.

    The gateway must be sent URLs the visitor's browser can actually reach.
    PUBLIC_BASE_URL is only a last resort — a wrong/unregistered domain there
    was exactly what produced "This site can't be reached" after paying.
    Order: admin setting → the page the visitor registered from (Origin
    header, validated) → the host this request came in on → .env."""
    configured = _clean_base(sslcommerz._get_setting(db, "payment_callback_base_url"))
    origin = _clean_base(request.headers.get("origin", "")) if request is not None else ""
    request_base = _clean_base(str(request.base_url)) if request is not None else ""
    from .. import site_url

    env_api = _clean_base(settings.public_base_url)
    env_web = _clean_base(settings.public_link_base_url) or _clean_base(settings.frontend_base_url) or site_url.site_base() or env_api

    def host(url: str) -> str:
        return re.sub(r"^https?://", "", url).split(":")[0].lower()

    trusted_origin = ""
    if origin and (origin in _allowed_origins() or (request_base and host(origin) == host(request_base))):
        trusted_origin = origin

    if configured:
        api_base = configured
    elif trusted_origin and host(trusted_origin) == host(request_base):
        api_base = trusted_origin  # same-domain deploy: keeps the browser's real https scheme
    elif request_base:
        api_base = request_base
    else:
        api_base = env_api
    web_base = trusted_origin or (configured if configured and not settings.frontend_base_url else "") or env_web or api_base
    return api_base, web_base


def _start_payment_session(
    db: Session,
    project: models.Project,
    registration: models.Registration,
    customer: models.Customer | None,
    request: Request | None = None,
) -> str:
    tran_id = f"QF{registration.id}{uuid.uuid4().hex[:10]}"
    payment = models.Payment(
        tran_id=tran_id,
        registration_id=registration.id,
        project_id=project.id,
        amount=int(project.payment_amount or 0),
        currency="BDT",
        status="pending",
    )
    base, web_base = _payment_bases(db, request)
    payment.return_base = web_base
    db.add(payment)
    db.commit()

    try:
        payment_url = _init_gateway_session(db, project, registration, customer, payment, base)
    except sslcommerz.SSLCommerzError:
        payment.status = "failed"  # the gateway never opened it — nothing can be paid on it
        db.commit()
        raise
    return payment_url


def _init_gateway_session(db, project, registration, customer, payment, base) -> str:
    tran_id = payment.tran_id
    payment_url = sslcommerz.init_session(
        db,
        tran_id=tran_id,
        amount=payment.amount,
        currency=payment.currency,
        success_url=f"{base}/api/public/payments/success",
        fail_url=f"{base}/api/public/payments/fail",
        cancel_url=f"{base}/api/public/payments/cancel",
        ipn_url=f"{base}/api/public/payments/ipn",
        customer_name=(customer.full_name if customer else "") or str(registration.data.get("full_name") or "Guest"),
        customer_email=(customer.email if customer else "") or str(registration.data.get("email") or ""),
        customer_phone=(customer.mobile if customer else "") or str(registration.data.get("mobile") or ""),
        customer_address=project.place or "",
        product_name=f"{project.title_part1} {project.title_part2}".strip() or project.name,
    )
    return payment_url


def _get_payment_by_tran_id(db: Session, tran_id: str) -> models.Payment:
    payment = db.query(models.Payment).filter(models.Payment.tran_id == tran_id).first()
    if payment is None:
        raise HTTPException(status_code=404, detail="পেমেন্ট পাওয়া যায়নি")
    return payment


def _confirm_payment(db: Session, payment: models.Payment, val_id: str, gateway_data: dict) -> bool:
    """Server-to-server validates the transaction with SSLCommerz before
    trusting it, then marks the payment successful and — exactly once —
    sends the registration confirmation email. Returns True on success."""
    if payment.status == "success":
        return True  # already confirmed (e.g. IPN arrived after the browser redirect)
    try:
        result = sslcommerz.validate_transaction(db, val_id=val_id)
    except sslcommerz.SSLCommerzError:
        return False

    status_ok = result.get("status") in ("VALID", "VALIDATED")
    # the validated transaction must be THIS payment, for at least its amount
    # SSLCommerz always echoes tran_id: a reply without it (or for another
    # payment) is not proof that THIS payment was made
    same_tran = str(result.get("tran_id") or "") == payment.tran_id
    currency = str(result.get("currency_type") or result.get("currency") or "BDT").upper()
    reused = bool(val_id) and db.query(models.Payment.id).filter(
        models.Payment.val_id == val_id, models.Payment.id != payment.id, models.Payment.status == "success"
    ).first() is not None
    try:
        paid_amount = float(result.get("currency_amount") or result.get("amount") or 0)
    except (TypeError, ValueError):
        paid_amount = 0.0
    valid = status_ok and same_tran and currency == "BDT" and not reused and paid_amount + 0.001 >= float(payment.amount)
    payment.gateway_response = gateway_data or result
    payment.val_id = val_id
    payment.card_type = result.get("card_type", "") or ""
    payment.bank_tran_id = result.get("bank_tran_id", "") or ""
    if not valid:
        db.flush()
        db.query(models.Payment).filter(
            models.Payment.id == payment.id, models.Payment.status != "success"
        ).update({models.Payment.status: "failed"}, synchronize_session=False)
        db.commit()
        db.refresh(payment)
        return payment.status == "success"

    # Atomic: when the browser redirect and the IPN arrive at the same moment
    # only one of them flips the payment to success and sends the email.
    won = (
        db.query(models.Payment)
        .filter(models.Payment.id == payment.id, models.Payment.status != "success")
        .update({models.Payment.status: "success"}, synchronize_session=False)
    )
    if not won:
        db.commit()
        db.refresh(payment)
        return True

    registration = (
        db.query(models.Registration).filter(models.Registration.id == payment.registration_id)
        .populate_existing().with_for_update().first()
    )
    if registration is not None:
        if registration.status == "expired":
            # paid after its seat was given back: the money is here, so the guest is in even when the event is full
            registration.status = "active"
            counters.release_seat(db, payment.project_id, -1)
        project = db.query(models.Project).filter(models.Project.id == payment.project_id).first()
        customer = (
            db.query(models.Customer).filter(models.Customer.id == registration.customer_id).first()
            if registration.customer_id
            else None
        )
        if project is not None:
            _promote_to_lead(db, project, registration, customer)  # paid → complete → lead check
            # one commit for "paid" and "complete": a stop in between leaves the payment pending, and the next
            # IPN / status check does the whole step again
            db.commit()
            _send_payment_success_email(db, project, customer, registration, payment)
    db.commit()
    db.refresh(payment)
    return True


def _reconcile_payment(db: Session, payment: models.Payment) -> bool | None:
    """Self-heal a payment whose success redirect / IPN never reached us:
    ask SSLCommerz by tran_id and, if it reports VALID, confirm it through
    the normal server-side validation (which also sends the email once).
    True = paid, False = SSLCommerz knows no payment, None = not known (no answer, or a payment we could not confirm)."""
    if payment.status == "success":
        return True
    try:
        records = sslcommerz.query_by_tran_id(db, tran_id=payment.tran_id)
    except sslcommerz.SSLCommerzError:
        return None
    for record in records:
        if str(record.get("status", "")).upper() in ("VALID", "VALIDATED") and record.get("val_id"):
            return _confirm_payment(db, payment, str(record["val_id"]), {"source": "tran_id_query", **record}) or None
    statuses = {str(r.get("status", "")).upper() for r in records}
    if payment.status == "pending" and statuses & {"FAILED", "CANCELLED", "EXPIRED"} and not statuses & {"PENDING", "UNATTEMPTED"}:
        payment.status = "cancelled" if "CANCELLED" in statuses else "failed"
        db.commit()
    return False


def _spa_url(payment: "models.Payment | None", db: Session, ok: bool) -> str:
    """Where the visitor goes after the gateway: the event's success / error
    page on the same web app they registered from."""
    base = (
        (payment.return_base if payment is not None else "")
        or _site_base()
    )
    if payment is None:
        return base or "/"
    project = db.query(models.Project).filter(models.Project.id == payment.project_id).first()
    slug = project.slug if project else ""
    path = "/register/success" if ok else "/register/error"
    query = (f"?q={slug}&payment={'success' if ok else payment.status}&tran_id={payment.tran_id}"
             f"&k={registration_proof.sign_payment(payment.tran_id)}")
    return f"{base}{path}{query}"


def _back_to_app(payment: "models.Payment | None", db: Session, ok: bool, title: str, message: str, reg_id: str = "", amount: int = 0) -> Response:
    """Send the visitor straight to the web app's receipt / error page (303,
    so the gateway's POST becomes a GET). Only when no app URL is known do we
    fall back to the small built-in result page."""
    url = _spa_url(payment, db, ok)
    if url.startswith("http"):
        return RedirectResponse(url, status_code=303)
    return _result_page(title, message, ok=ok, reg_id=reg_id, amount=amount, next_url=url)


def _result_page(title: str, message: str, ok: bool, reg_id: str = "", amount: int = 0, next_url: str = "") -> HTMLResponse:
    color = "#15803d" if ok else "#B42318"
    bg = "#ecfdf3" if ok else "#FEF3F2"
    icon = "✓" if ok else "✕"
    details = (
        f'<p style="margin:6px 0 0;color:#64748b;font-size:13px">রেজিস্ট্রেশন আইডি: <b>{escape(reg_id)}</b></p>'
        if reg_id
        else ""
    )
    amount_row = (
        f'<p style="margin:2px 0 0;color:#64748b;font-size:13px">পরিশোধিত: <b>৳{amount}</b></p>'
        if ok and amount
        else ""
    )
    safe_next = escape(next_url, quote=True)
    refresh = f'<meta http-equiv="refresh" content="5;url={safe_next}" />' if next_url else ""
    button = (
        f'<a href="{safe_next}" style="display:inline-block;margin-top:20px;padding:10px 22px;border-radius:999px;'
        f'background:#2554C7;color:#fff;text-decoration:none;font-size:14px;font-weight:bold">'
        f'{"রসিদ দেখুন" if ok else "আবার চেষ্টা করুন"}</a>'
        if next_url
        else ""
    )
    html = f"""
    <!doctype html>
    <html>
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {refresh}
        <title>{escape(title)}</title>
      </head>
      <body style="margin:0;background:#f5f7fb;padding:40px 16px;font-family:Arial,'Noto Sans Bengali',sans-serif;color:#0f172a;display:flex;justify-content:center">
        <div style="max-width:420px;width:100%;background:#fff;border:1px solid #e2e8f0;border-radius:20px;padding:34px 28px;text-align:center;box-shadow:0 18px 45px rgba(15,23,42,.12)">
          <div style="width:60px;height:60px;line-height:60px;border-radius:50%;background:{bg};color:{color};font-size:30px;font-weight:bold;margin:0 auto">{icon}</div>
          <h1 style="margin:16px 0 6px;font-size:22px">{escape(title)}</h1>
          <p style="margin:0;color:#475569;font-size:14px;line-height:1.6">{escape(message)}</p>
          {details}
          {amount_row}
          {button}
        </div>
      </body>
    </html>
    """
    return HTMLResponse(content=html)


@router.get("/payments/{tran_id}/status", response_model=schemas.PaymentStatusOut)
def payment_status(tran_id: str, k: str = "", db: Session = Depends(get_db)):
    """Receipt data for the success page — works on any device/browser (no
    localStorage needed): payment result + the full registration and the
    form's field labels. A still-pending payment is re-checked with
    SSLCommerz first, so a lost redirect/IPN heals itself here."""
    payment = _get_payment_by_tran_id(db, tran_id)
    if payment.status == "pending":
        _reconcile_payment(db, payment)
        db.refresh(payment)
    registration = db.query(models.Registration).filter(models.Registration.id == payment.registration_id).first()
    project = db.query(models.Project).filter(models.Project.id == payment.project_id).first()
    if not registration_proof.check_payment(payment.tran_id, k):
        # no receipt proof (a shared / guessed link): the result only, no personal data
        return schemas.PaymentStatusOut(
            tran_id=payment.tran_id, status=payment.status, amount=payment.amount, currency=payment.currency,
            reg_id="", project_slug=project.slug if project else "",
            event_title=(f"{project.title_part1} {project.title_part2}".strip() if project else ""),
            customer_name="", created_at=payment.created_at, card_type="", bank_tran_id="",
            reg_date=None, data={}, labels={}, email_status="", verify_sig="",
        )
    customer = (
        db.query(models.Customer).filter(models.Customer.id == registration.customer_id).first()
        if registration and registration.customer_id
        else None
    )
    return schemas.PaymentStatusOut(
        tran_id=payment.tran_id,
        status=payment.status,
        amount=payment.amount,
        currency=payment.currency,
        reg_id=registration.reg_id if registration else "",
        project_slug=project.slug if project else "",
        event_title=(f"{project.title_part1} {project.title_part2}".strip() if project else ""),
        customer_name=(customer.full_name if customer else ""),
        created_at=payment.created_at,
        card_type=payment.card_type or "",
        bank_tran_id=payment.bank_tran_id or "",
        reg_date=registration.created_at if registration else None,
        data=dict(registration.data or {}) if registration else {},
        labels={f.key: f.label for f in project.form_fields} if project else {},
        email_status=(registration.email_status or "") if registration else "",
        verify_sig=registration_proof.sign(registration.reg_id) if registration else "",
    )


async def _gateway_form(request: Request) -> dict:
    """What SSLCommerz sent. Read here so the payment routes stay plain `def`: they ask SSLCommerz again (up to
    20 s), which must run in a thread and not stop everybody else on this worker."""
    return dict(await request.form() if request.method == "POST" else request.query_params)


@router.post("/payments/success")
@router.get("/payments/success")
def payment_success(form: dict = Depends(_gateway_form), db: Session = Depends(get_db)):
    tran_id = form.get("tran_id", "")
    val_id = form.get("val_id", "")
    payment = db.query(models.Payment).filter(models.Payment.tran_id == tran_id).first() if tran_id else None
    if payment is None:
        return _result_page("পেমেন্ট ব্যর্থ হয়েছে", "লেনদেনের তথ্য পাওয়া যায়নি।", ok=False)

    ok = _confirm_payment(db, payment, val_id, form) if val_id else _reconcile_payment(db, payment)
    registration = db.query(models.Registration).filter(models.Registration.id == payment.registration_id).first()
    reg_id = registration.reg_id if registration else ""
    if ok:
        return _back_to_app(
            payment, db, True,
            "পেমেন্ট সফল হয়েছে!",
            "আপনার রেজিস্ট্রেশন এবং পেমেন্ট সফলভাবে সম্পন্ন হয়েছে। একটি কনফার্মেশন ইমেইল পাঠানো হয়েছে।",
            reg_id=reg_id, amount=payment.amount,
        )
    return _back_to_app(
        payment, db, False,
        "পেমেন্ট যাচাই করা যায়নি",
        "পেমেন্টটি যাচাই করা সম্ভব হয়নি। টাকা কেটে থাকলে সাপোর্টে যোগাযোগ করুন।",
        reg_id=reg_id,
    )


@router.post("/payments/fail")
@router.get("/payments/fail")
def payment_fail(form: dict = Depends(_gateway_form), db: Session = Depends(get_db)):
    tran_id = form.get("tran_id", "")
    payment = db.query(models.Payment).filter(models.Payment.tran_id == tran_id).first() if tran_id else None
    if payment and payment.status == "pending":
        payment.status = "failed"
        payment.gateway_response = form
        db.commit()
    return _back_to_app(payment, db, False, "পেমেন্ট ব্যর্থ হয়েছে", "দুঃখিত, আপনার পেমেন্টটি সম্পন্ন হয়নি। আবার চেষ্টা করুন।")


@router.post("/payments/cancel")
@router.get("/payments/cancel")
def payment_cancel(form: dict = Depends(_gateway_form), db: Session = Depends(get_db)):
    tran_id = form.get("tran_id", "")
    payment = db.query(models.Payment).filter(models.Payment.tran_id == tran_id).first() if tran_id else None
    if payment and payment.status == "pending":
        payment.status = "cancelled"
        payment.gateway_response = form
        db.commit()
    return _back_to_app(payment, db, False, "পেমেন্ট বাতিল করা হয়েছে", "আপনি পেমেন্ট প্রক্রিয়াটি বাতিল করেছেন। রেজিস্ট্রেশন সম্পন্ন করতে আবার চেষ্টা করুন।")


@router.post("/payments/ipn")
def payment_ipn(form: dict = Depends(_gateway_form), db: Session = Depends(get_db)):
    """Server-to-server notification — the source of truth even if the
    customer closes the browser before the success redirect completes."""
    tran_id = form.get("tran_id", "")
    val_id = form.get("val_id", "")
    payment = db.query(models.Payment).filter(models.Payment.tran_id == tran_id).first() if tran_id else None
    if payment is None:
        return {"ok": False}
    if form.get("verify_sign"):
        _sid, store_password, _sb = sslcommerz.get_credentials(db)
        if not sslcommerz.verify_ipn_signature(form, store_password):
            logger.warning("SSLCommerz IPN with a bad signature for %s ignored", tran_id)
            return {"ok": False, "reason": "bad signature"}
    ok = _confirm_payment(db, payment, val_id, form) if val_id else _reconcile_payment(db, payment)
    return {"ok": ok}


@router.get("/registrations/{project_ref}/{reg_id}/email-status")
def registration_email_status(
    project_ref: str, reg_id: str, db: Session = Depends(get_db)
):
    project = _find_project(db, project_ref)
    registration = (
        db.query(models.Registration)
        .filter(
            models.Registration.project_id == project.id,
            models.Registration.reg_id == reg_id,
        )
        .first()
    )
    if registration is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    status = registration.email_status or "not_requested"
    return {"status": status, "email_sent": status == "sent"}


def _render_template(
    html: str,
    customer,
    project,
    registration,
    include_registration_details: bool = True,
    payment=None,
) -> str:
    field_labels = {field.key: field.label for field in project.form_fields}
    # the ready templates show the ID on top already ({{reg_id}}) — not twice
    details = [] if "{{reg_id}}" in html else [("রেজিস্ট্রেশন আইডি", registration.reg_id or "")]
    for key, value in (registration.data or {}).items():
        details.append((field_labels.get(key) or _titleize(key), value))
    details.append(("রেজিস্ট্রেশনের সময়", registration.created_at or ""))
    if payment is not None:
        details.append(("পরিশোধিত অর্থ", f"৳{payment.amount} {payment.currency or 'BDT'}"))
        details.append(("ট্রানজ্যাকশন আইডি", payment.tran_id or ""))
        if payment.card_type:
            details.append(("পেমেন্টের মাধ্যম", payment.card_type))

    detail_rows = []
    for index, (label, value) in enumerate(details):
        border = "border-bottom:1px solid #e2e8f0;" if index < len(details) - 1 else ""
        safe_value = ", ".join(map(str, value)) if isinstance(value, list) else str(value or "—")
        detail_rows.append(
            "<tr>"
            f'<td style="padding:7px 0;color:#64748b;vertical-align:top;{border}">{escape(str(label))}</td>'
            f'<td align="right" style="padding:7px 0 7px 14px;font-weight:bold;color:#334155;'
            f'word-break:break-word;vertical-align:top;{border}">{escape(safe_value)}</td>'
            "</tr>"
        )

    details_html = "".join(detail_rows)
    legacy_default_markers = (
        "{{reg_id}}",
        "{{customer_name}}",
        "{{event_title}}",
        "{{event_date}}",
        "{{event_place}}",
    )
    if (
        include_registration_details
        and "{{registration_details}}" not in html
        and all(marker in html for marker in legacy_default_markers)
    ):
        html = re.sub(
            r'(<table[^>]*style="[^"]*font-size:14px[^"]*"[^>]*>).*?(</table>)',
            r"\1{{registration_details}}\2",
            html,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )

    # Every registration email must contain the event's current form fields.
    # Custom/library templates do not need to add the placeholder manually.
    if include_registration_details and "{{registration_details}}" not in html:
        automatic_details = (
            '<div style="margin:24px 0;padding:18px;border:1px solid #e2e8f0;'
            'border-radius:14px;background:#ffffff">'
            '<h2 style="margin:0 0 10px;color:#0f172a;font-size:16px">'
            "রেজিস্ট্রেশনের তথ্য</h2>"
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="font-size:14px">'
            f"{details_html}</table></div>"
        )
        closing_body = html.lower().rfind("</body>")
        html = (
            html[:closing_body] + automatic_details + html[closing_body:]
            if closing_body >= 0
            else html + automatic_details
        )

    replacements = {
        "{{customer_name}}": (customer.full_name if customer else "") or str((registration.data or {}).get("full_name") or ""),
        "{{mobile}}": (customer.mobile if customer else "") or str((registration.data or {}).get("mobile") or ""),
        "{{email}}": (customer.email if customer else "") or str((registration.data or {}).get("email") or ""),
        "{{event_title}}": f"{project.title_part1} {project.title_part2}".strip(),
        "{{event_date}}": str(project.display_date or project.event_date or ""),
        "{{event_place}}": project.place or "",
        "{{reg_id}}": registration.reg_id or "",
        "{{slip_no}}": registration.reg_id or "",
        "{{amount}}": str(payment.amount) if payment is not None else str(project.payment_amount or ""),
        "{{tran_id}}": (payment.tran_id or "") if payment is not None else "",
        "{{payment_method}}": (payment.card_type or "") if payment is not None else "",
        "{{helpline}}": getattr(project, "helpline_number", "") or contact_keys.DEFAULT_HELPLINE,
        "{{verify_url}}": _verify_url(registration),
        "{{logo_url}}": _public_asset("/quantum-favicon.png"),
        "{{org_name}}": ORG_NAME,
        "{{registration_details}}": details_html,
    }
    for k, v in replacements.items():
        # guest-typed values must not inject HTML into the email body
        if include_registration_details and k != "{{registration_details}}":
            v = escape(str(v))
        html = html.replace(k, v)
    return html


ORG_NAME = "Quantum Foundation"


def _site_base() -> str:
    """Where the public pages run (the program-link domain when set; see site_url.py)."""
    from .. import site_url

    return site_url.public_base()


def _public_asset(path: str) -> str:
    """Absolute link to a file of the web app (images in an email need one)."""
    base = _site_base()
    return f"{base}{path}" if base else path


def _verify_url(registration) -> str:
    """The card's QR link: the verify page checks the signed ID (valid / invalid)."""
    from urllib.parse import quote

    base = _site_base()
    if not (base and registration.reg_id):
        return ""
    return f"{base}/verify/{quote(registration.reg_id)}?s={quote(registration_proof.sign(registration.reg_id))}"


def _titleize(key: str) -> str:
    return str(key or "").replace("_", " ").title()

import logging
import smtplib
import ssl
from email.utils import formataddr
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from ..database import SessionLocal

logger = logging.getLogger(__name__)

def _send_email(to: str, subject: str, html: str, cc: list[str] | None = None) -> bool:
    sent, _ = _send_email_detailed(to, subject, html, cc)
    return sent


def _send_email_detailed(
    to: str, subject: str, html: str, cc: list[str] | None = None,
    attachments: list[dict[str, str]] | None = None,
) -> tuple[bool, str]:
    """Kept for existing callers — the SMTP code lives in app/mailer.py."""
    from ..mailer import send_email

    return send_email(to, subject, html, cc, attachments)

def _get_setting(db, key: str) -> str:
    s = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    return s.value if s else ""


@router.get("/verify/{reg_id}")
def verify_registration(reg_id: str, s: str = "", db: Session = Depends(get_db)):
    """What a scanned QR shows: VALID / INVALID and the full registration.

    INVALID when the signature does not match (fake / edited card), the
    registration no longer exists, or a paid event's payment is not complete."""
    reg_id = (reg_id or "").strip().upper()
    if not registration_proof.check(reg_id, s):
        return {"valid": False, "reason": "fake", "message": "এই QR / কার্ড যাচাই করা যায়নি — এটি নকল বা পরিবর্তিত।", "reg_id": reg_id}
    registration = db.query(models.Registration).filter(models.Registration.reg_id == reg_id).first()
    if registration is None:
        return {"valid": False, "reason": "not_found", "message": "এই রেজিস্ট্রেশন আর নেই (মুছে ফেলা হয়েছে বা বাতিল)।", "reg_id": reg_id}
    project = db.query(models.Project).filter(models.Project.id == registration.project_id).first()
    payment = _latest_payment(db, registration.id)
    needs_payment = bool(project and project.enable_payment and int(project.payment_amount or 0) > 0)
    paid = payment is not None and payment.status == "success"
    valid = (not needs_payment) or paid
    labels = {f.key: f.label for f in project.form_fields} if project else {}
    return {
        "valid": valid,
        "reason": "ok" if valid else "payment_pending",
        "message": "বৈধ রেজিস্ট্রেশন ✓" if valid else "পেমেন্ট সম্পন্ন হয়নি — এই কার্ড এখনো বৈধ নয়।",
        "reg_id": registration.reg_id,
        "event_title": (f"{project.title_part1} {project.title_part2}".strip() or project.name) if project else "",
        "event_date": project.display_date if project else "",
        "event_time": project.display_time if project else "",
        "place": project.place if project else "",
        "registered_at": registration.created_at,
        "data": dict(registration.data or {}),
        "labels": labels,
        "payment": {
            "required": needs_payment,
            "status": payment.status if payment else ("not_required" if not needs_payment else "none"),
            "amount": payment.amount if payment else int(project.payment_amount or 0) if project else 0,
            "tran_id": payment.tran_id if payment else "",
            "method": (payment.card_type or "") if payment else "",
        },
    }
