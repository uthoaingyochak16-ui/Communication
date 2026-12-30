from datetime import date, datetime, timedelta
import os
import re
import uuid
from typing import Any, Optional, cast

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import String, and_, case, cast as sql_cast, exists, false, func, or_, select as db_select
from sqlalchemy.orm import Session, selectinload

from .. import contact_keys, lead_tools, models, schemas, stages
from ..auth import get_current_user, require_admin, require_customer_access, require_customer_attendance_access, require_customer_edit_access, \
    require_customer_profile_edit
from ..database import get_db, name_sort
from ..paging import keyset_page, set_total
from .. import permissions
from ..permissions import require_admin_or_perm, require_super_admin
from ..config import settings
from ..image_utils import remove_old_upload, save_image_pair, validate_image_upload
from ..search_text import ilike, json_text_match, registration_search
from .notifications import notify

router = APIRouter(prefix="/api/customers", tags=["customers"])
fields_router = APIRouter(prefix="/api/customer-fields", tags=["customer-fields"])


def _get_last_assignment_summary(db: Session, customer_id: str) -> tuple[str | None, datetime | None]:
    task = (
        db.query(models.Task)
        .filter(
            models.Task.customer_id == customer_id,
            models.Task.assigned_to.isnot(None),
            models.Task.assigned_at.isnot(None),
        )
        .order_by(models.Task.assigned_at.desc(), models.Task.created_at.desc())
        .first()
    )
    if task is not None and task.assigned_to:
        return task.assignee.name if getattr(task, "assignee", None) else None, task.assigned_at

    followup = (
        db.query(models.CustomerFollowUp)
        .filter(
            models.CustomerFollowUp.customer_id == customer_id,
            models.CustomerFollowUp.assigned_to.isnot(None),
        )
        .order_by(models.CustomerFollowUp.created_at.desc(), models.CustomerFollowUp.scheduled_at.desc())
        .first()
    )
    if followup is not None and followup.assigned_to:
        return followup.assignee.name if getattr(followup, "assignee", None) else None, followup.created_at

    return None, None


def _to_out(
    db: Session,
    c: models.Customer,
    stage_override: str = "",
    last_assigned_comm_name: str | None = None,
    last_assigned_at: datetime | None = None,
    programs_count: int | None = None,
    age_override: int | None = None,
) -> schemas.CustomerOut:
    count = programs_count if programs_count is not None else db.query(models.Registration).filter(models.Registration.customer_id == c.id).count()
    return schemas.CustomerOut(
        id=c.id,
        full_name=c.full_name,
        mobile=c.mobile,
        email=c.email,
        profile_image_url=c.profile_image_url or "",
        profile_image_original_url=c.profile_image_original_url or "",
        location=c.location or "",
        profession=c.profession or "",
        age=c.age if c.age is not None else age_override,
        stage=stage_override or c.stage or "",
        customer_problem="",
        executive_remarks="",
        first_following_date=None,
        next_following_date=None,
        last_assigned_comm_name=last_assigned_comm_name,
        last_assigned_at=last_assigned_at,
        extra_data=c.extra_data or {},
        father_name=c.father_name or str((c.extra_data or {}).get("father_name") or ""),
        mother_name=c.mother_name or str((c.extra_data or {}).get("mother_name") or ""),
        followup_active=c.followup_active is not False,
        programs_count=count,
        **_all_contacts(db, c),
        created_at=c.created_at,
        updated_at=c.updated_at,
    )

def _all_contacts(db: Session, c: models.Customer) -> dict:
    """mobiles / emails: every number and e-mail of the guest, main one first."""
    extra = db.query(models.CustomerContact.kind, models.CustomerContact.value).filter(
        models.CustomerContact.customer_id == c.id).order_by(models.CustomerContact.created_at).all()
    return {
        "mobiles": ([c.mobile] if c.mobile else []) + [v for k, v in extra if k == "phone"],
        "emails": ([c.email] if c.email else []) + [v for k, v in extra if k == "email"],
    }


def _get_or_404(db: Session, customer_id: str, user: Optional[models.User] = None) -> models.Customer:
    """The guest, or 404 — also when the guest belongs only to other groups."""
    customer = db.query(models.Customer).filter(models.Customer.id == customer_id).first()
    if customer is None or (user is not None and not permissions.customer_visible(db, user, customer_id)):
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    return customer


def _get_for_view(db: Session, customer_id: str, user: models.User) -> tuple[models.Customer, str]:
    """The guest for READING, with the access level: "full" (own group / assigned / global / Super Admin) or "view"
    (another group's admin: read only, no edit, no follow-up). 404 for anyone else."""
    customer = db.query(models.Customer).filter(models.Customer.id == customer_id).first()
    access = permissions.customer_access(db, user, customer_id) if customer is not None else None
    if access is None:
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    return customer, access


def _followup_out(item: models.CustomerFollowUp) -> schemas.CustomerFollowUpOut:
    return schemas.CustomerFollowUpOut(
        id=item.id,
        customer_id=item.customer_id,
        assigned_to=item.assigned_to,
        assignee_name=item.assignee.name if item.assignee else None,
        assignee_image_url=item.assignee.profile_image_url if item.assignee else "",
        created_by=item.created_by,
        creator_name=item.creator.name if item.creator else None,
        creator_image_url=item.creator.profile_image_url if item.creator else "",
        scheduled_at=item.scheduled_at,
        note=item.note or "",
        result=item.result or "",
        stage=item.stage or "",
        completed=bool(item.completed),
        completed_at=item.completed_at,
        created_at=item.created_at,
    )


def _validate_followup_assignee(db: Session, user_id: str | None) -> models.User | None:
    if not user_id:
        return None
    user = db.query(models.User).filter(
        models.User.id == user_id,
        models.User.role.in_(("executive", "admin")),  # admins can be given follow-ups too
        models.User.is_active.is_(True),
    ).first()
    if user is None:
        raise HTTPException(status_code=400, detail="ফলোআপ শুধু সক্রিয় বাণীবাহক বা এডমিনকে এসাইন করা যাবে")
    return user


def _norm_alias(value: str) -> str:
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


# "age" / "বয়স" (both Unicode spellings of য়) and date-of-birth keys, compared
# after dropping spaces, punctuation and Bangla vowel signs
_AGE_KEYS = {_norm_alias(k) for k in ("age", "guest_age", "client_age", "বয়স", "বয়স")}
_DOB_KEYS = {_norm_alias(k) for k in ("date_of_birth", "dob", "birth_date", "birthdate", "birthday",
                                       "জন্ম তারিখ")}


def _age_from_dob(value: object) -> int | None:
    text = str(value or "").strip().translate(BN_DIGITS)
    if not text:
        return None
    born = None
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
    try:
        if m:
            born = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        else:
            born = datetime.fromisoformat(text[:10]).date()
    except ValueError:
        return None
    today = models.bd_now().date()  # Dhaka day (the server clock runs in UTC)
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    return age if 0 <= age <= 130 else None


def _age_from_data(data: object) -> int | None:
    """Age written on a form (or worked out from a date of birth)."""
    if not isinstance(data, dict):
        return None
    dob = None
    for key, value in data.items():
        norm = _norm_alias(key)
        if norm in _AGE_KEYS and value not in (None, ""):
            try:
                age = int(float(str(value).strip().translate(BN_DIGITS)))
            except (TypeError, ValueError):
                continue
            if 0 <= age <= 130:
                return age
        elif norm in _DOB_KEYS and value:
            dob = value
    return _age_from_dob(dob) if dob else None


def _derived_age_stage(db: Session, customers: list) -> dict[str, tuple[int | None, str]]:
    """Age and stage for guests whose profile columns are still empty — the
    profile page shows them from the registration / manual-entry form (age or
    date of birth) and from the latest contact (stage), so the guest list does
    the same (batched: a few queries per page, never per row)."""
    out: dict[str, tuple[int | None, str]] = {}
    need_age = [c.id for c in customers if c.age is None]
    need_stage = [c.id for c in customers if not c.stage]
    ages: dict[str, int] = {}
    for c in customers:
        if c.age is None:
            found = _age_from_data(c.extra_data or {})
            if found is not None:
                ages[c.id] = found
    missing = [cid for cid in need_age if cid not in ages]
    if missing:
        for cid, data in (
            db.query(models.Registration.customer_id, models.Registration.data)
            .filter(models.Registration.customer_id.in_(missing))
            .order_by(models.Registration.created_at.desc())
            .all()
        ):
            if cid not in ages:
                found = _age_from_data(data or {})
                if found is not None:
                    ages[cid] = found
    missing = [cid for cid in need_age if cid not in ages]
    if missing:
        for cid, age, data in (
            db.query(models.Task.customer_id, models.Task.age, models.Task.manual_lead_data)
            .filter(models.Task.customer_id.in_(missing))
            .order_by(models.Task.created_at.desc())
            .all()
        ):
            if cid in ages:
                continue
            if age:
                ages[cid] = int(age)
            else:
                found = _age_from_data(data or {})
                if found is not None:
                    ages[cid] = found
    stages_found: dict[str, str] = {}
    if need_stage:
        for cid, stage in (
            db.query(models.Task.customer_id, models.Task.stage)
            .filter(models.Task.customer_id.in_(need_stage), models.Task.stage.is_not(None), models.Task.stage != "")
            .order_by(func.coalesce(models.Task.completed_at, models.Task.created_at).desc())
            .all()
        ):
            stages_found.setdefault(cid, stage)
    for c in customers:
        out[c.id] = (ages.get(c.id), stages_found.get(c.id, ""))
    return out


def _latest_followup_stage():
    """SQL: the guest's latest non-empty follow-up stage (what the list shows)."""
    return (
        db_select(models.CustomerFollowUp.stage)
        .where(models.CustomerFollowUp.customer_id == models.Customer.id,
               models.CustomerFollowUp.stage.is_not(None), models.CustomerFollowUp.stage != "")
        .order_by(models.CustomerFollowUp.updated_at.desc())
        .limit(1)
        .correlate(models.Customer)
        .scalar_subquery()
    )


CUSTOMER_SORTS = {
    # key: (columns, descending) — last column is unique so keyset paging is exact
    "updated:desc": ((models.Customer.updated_at, models.Customer.id), True),
    "created:desc": ((models.Customer.created_at, models.Customer.id), True),
    "created:asc": ((models.Customer.created_at, models.Customer.id), False),
    "name:asc": ((name_sort(models.Customer.full_name), models.Customer.id), False),
    "name:desc": ((name_sort(models.Customer.full_name), models.Customer.id), True),
}
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
SEARCH_MATCH_CAP = 10_001  # one past the count cap, so "10,000+" still shows


def customer_search_filter(db: Session, term: str, capped: bool = True):
    """Index-friendly guest search (built for billions of rows):
    registration ID → exact · phone digits → prefix on the local number ·
    e-mail → prefix · name → word-prefix or (trigram) contains."""
    term = term.strip()
    ascii_term = term.translate(BN_DIGITS)
    digits = re.sub(r"\D", "", ascii_term)
    if re.fullmatch(r"(?i)qf-?[0-9a-z]{4,}", ascii_term):
        return models.Customer.id.in_(
            db.query(models.Registration.customer_id).filter(models.Registration.reg_id == ascii_term.upper())
        )
    if digits and len(digits) >= 3 and len(digits) >= len(re.sub(r"[\s+()-]", "", ascii_term)) - 1:
        if digits.startswith("880"):
            digits = "0" + digits[3:]
        elif not digits.startswith("0") and len(digits) >= 10:
            digits = "0" + digits
        # live search: the start of the number, or (from 4 digits) any part of it
        cond = models.Customer.mobile.like(f"{digits}%")
        if len(digits) >= 4:
            cond = or_(cond, models.Customer.mobile.like(f"%{digits.lstrip('0') or digits}%"))
            # the guest's extra numbers (customer_contacts)
            cond = or_(cond, models.Customer.id.in_(db.query(models.CustomerContact.customer_id).filter(
                models.CustomerContact.kind == "phone", models.CustomerContact.key.like(f"%{digits.lstrip('0') or digits}%"))))
        if not capped:
            return cond
        return models.Customer.id.in_(
            db.query(models.Customer.id).filter(cond).limit(SEARCH_MATCH_CAP).scalar_subquery()
        )
    # Guest profiles may contain important information in standard columns,
    # custom profile fields, registration answers, follow-ups and lead tasks.
    # Search every one of those places so the list really behaves as an
    # "any information" search rather than only matching name / location.
    registration_matches = db.query(models.Registration.customer_id).filter(
        registration_search(models.Registration, term)
    )
    followup_matches = db.query(models.CustomerFollowUp.customer_id).filter(
        or_(ilike(models.CustomerFollowUp.stage, term), ilike(models.CustomerFollowUp.note, term), ilike(models.CustomerFollowUp.result, term))
    )
    task_matches = db.query(models.Task.customer_id).filter(
        models.Task.customer_id.is_not(None),
        or_(ilike(models.Task.stage, term), ilike(models.Task.title, term), ilike(models.Task.customer_problem, term), ilike(models.Task.executive_remarks, term))
    )
    exact_or_any_field = or_(
        ilike(models.Customer.id, term),
        ilike(models.Customer.full_name, term),
        ilike(models.Customer.mobile, term),
        ilike(models.Customer.email, term),
        ilike(models.Customer.location, term),
        ilike(models.Customer.profession, term),
        ilike(models.Customer.stage, term),
        ilike(models.Customer.customer_problem, term),
        ilike(models.Customer.executive_remarks, term),
        ilike(models.Customer.father_name, term),
        ilike(models.Customer.mother_name, term),
        ilike(sql_cast(models.Customer.age, String), term),
        json_text_match(models.Customer.extra_data, term),
        models.Customer.id.in_(registration_matches),
        models.Customer.id.in_(followup_matches),
        models.Customer.id.in_(task_matches),
        # the guest's extra numbers / e-mails (customer_contacts)
        models.Customer.id.in_(db.query(models.CustomerContact.customer_id).filter(ilike(models.CustomerContact.value, term))),
    )
    # One-character typing still stays responsive, while complete words match
    # anywhere in the profile (including Bangla values stored in JSON).
    cond = models.Customer.full_name.ilike(f"{term}%") if len(term) == 1 else exact_or_any_field
    if not capped:  # caller already narrowed to a small set (e.g. one communicator's guests)
        return cond
    # Collect matches through the (trigram) index first, capped, then let the
    # caller sort / page them. Without this, a rare or unknown word makes the
    # planner walk the whole sort index checking every row (minutes at 1B+).
    return models.Customer.id.in_(
        db.query(models.Customer.id).filter(cond).limit(SEARCH_MATCH_CAP).scalar_subquery()
    )


# ── Guest list: per-field filters ("ফিল্টার" button) ─────────────────────
# key → (label, kind). kind decides the box: number / date (calendar) / select
FIXED_FILTER_FIELDS = [
    ("smart", "Smart profile search", "text"),
    ("age", "বয়স", "number"),
    ("date_of_birth", "জন্ম তারিখ", "date"),
    ("stage", "স্টেজ", "select"),
    ("communicator", "বাণীবাহক", "select"),
    ("profession", "পেশা", "text"),
    ("location", "এলাকা", "text"),
    ("marriage_date", "বিবাহের তারিখ", "date"),
]

# where a date of birth / marriage date may be written on a form or profile
_DATE_FIELD_KEYS = {
    "date_of_birth": ("date_of_birth", "dob", "birth_date", "birthdate", "birthday", "জন্ম তারিখ", "জন্মতারিখ"),
    "marriage_date": ("marriage_date", "marriage_day", "wedding_date", "anniversary", "marriage_anniversary",
                      "বিবাহের তারিখ", "বিয়ের তারিখ", "বিবাহ বার্ষিকী", "বিবাহ দিবস"),
}


def _filter_communicators(db: Session, user: models.User) -> list[dict]:
    """Communicators the user may see (their own groups' communicators and
    admins; everyone for a Super Admin). Someone without the right to see
    others' work only gets themself."""
    if not permissions.sees_all_tasks(db, user):
        return [{"value": user.id, "label": user.name}]
    roles = db.query(models.Role.id).filter(models.Role.key.in_(("communicator", "admin")))
    members = db.query(models.GroupMember.user_id).filter(models.GroupMember.role_id.in_(roles))
    groups = permissions.visible_group_ids(db, user)
    if groups is not None:
        members = members.filter(models.GroupMember.group_id.in_(groups)) if groups else members.filter(false())
    people = (
        db.query(models.User.id, models.User.name)
        .filter(models.User.is_active.is_(True), or_(models.User.id.in_(members), models.User.role == "executive" if groups is None else false()))
        .order_by(models.User.name)
        .all()
    )
    return [{"value": uid, "label": name} for uid, name in people]


@router.get("/filter-fields", dependencies=[Depends(require_customer_access)])
def customer_filter_fields(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The guest list's filter list: বয়স, জন্ম তারিখ, স্টেজ, বাণীবাহক, পেশা,
    এলাকা, বিবাহের তারিখ. Stage and communicator options are built here
    (communicators by the user's own access)."""
    options = {
        "stage": [{"value": st, "label": st} for st in stages.get_stages(db)],
        "communicator": _filter_communicators(db, current_user),
    }
    return [{"key": k, "label": label, "type": kind, "options": options.get(k, [])} for k, label, kind in FIXED_FILTER_FIELDS]


def _date_variants(value: str) -> list[str]:
    """2026-05-12 → the ways people write it: 2026-05-12, 12/05/2026, 12-05-2026, 12.05.2026."""
    try:
        d = datetime.fromisoformat(value[:10]).date()
    except ValueError:
        return [value]
    return [d.isoformat(), d.strftime("%d/%m/%Y"), d.strftime("%d-%m-%Y"), d.strftime("%d.%m.%Y"),
            f"{d.day}/{d.month}/{d.year}"]


def _date_in_data(field: str, value: str):
    """Guests whose profile / registration / lead form has this date for `field`."""
    from ..search_text import json_text_match

    variants = _date_variants(value)
    conds = []
    for v in variants:
        conds.append(json_text_match(models.Customer.extra_data, v))
        conds.append(exists().where(models.Registration.customer_id == models.Customer.id,
                                    json_text_match(models.Registration.data, v)))
        conds.append(exists().where(models.Task.customer_id == models.Customer.id,
                                    json_text_match(models.Task.manual_lead_data, v)))
    # the date must sit under a matching key (not any date anywhere)
    key_conds = []
    for alias in _DATE_FIELD_KEYS[field]:
        key_conds.append(json_text_match(models.Customer.extra_data, alias))
        key_conds.append(exists().where(models.Registration.customer_id == models.Customer.id,
                                        json_text_match(models.Registration.data, alias)))
        key_conds.append(exists().where(models.Task.customer_id == models.Customer.id,
                                        json_text_match(models.Task.manual_lead_data, alias)))
    return and_(or_(*conds), or_(*key_conds))


def _smart_profile_match(value: str):
    """Search profile history with alternative terms separated by |."""
    terms = [part.strip() for part in re.split(r"[|\n]+", value) if part.strip()][:12]
    conditions = []
    for term in terms:
        conditions.extend((
            ilike(models.Customer.full_name, term), ilike(models.Customer.location, term),
            ilike(models.Customer.profession, term), ilike(models.Customer.email, term),
            json_text_match(models.Customer.extra_data, term),
            exists().where(models.Registration.customer_id == models.Customer.id,
                           json_text_match(models.Registration.data, term)),
            exists().where(models.Task.customer_id == models.Customer.id,
                           json_text_match(models.Task.manual_lead_data, term)),
            exists().where(models.CustomerFollowUp.customer_id == models.Customer.id,
                           ilike(models.CustomerFollowUp.note, term)),
        ))
    return or_(*conditions) if conditions else None


def _apply_field_filters(db: Session, query, filters: dict):
    """{field: value} from the filter list → conditions (all must match)."""
    from ..search_text import BN_DIGITS, ilike, json_text_match

    for key, raw in (filters or {}).items():
        value = str(raw or "").strip()
        if not value:
            continue
        if key == "smart":
            condition = _smart_profile_match(value)
            if condition is not None:
                query = query.filter(condition)
        elif key in ("full_name", "profession", "location", "father_name", "mother_name", "customer_problem"):
            query = query.filter(ilike(getattr(models.Customer, key), value))
        elif key == "mobile":
            digits = re.sub(r"\D", "", value.translate(BN_DIGITS))
            k = contact_keys.phone_key(digits) if len(digits) >= 4 else digits
            if k:
                query = query.filter(or_(
                    models.Customer.mobile_key.like(f"%{k}%"), models.Customer.mobile.like(f"%{digits}%"),
                    models.Customer.id.in_(db.query(models.CustomerContact.customer_id).filter(
                        models.CustomerContact.kind == "phone", models.CustomerContact.key.like(f"%{k}%"))),
                ))
        elif key == "email":
            query = query.filter(or_(
                ilike(models.Customer.email, value),
                models.Customer.id.in_(db.query(models.CustomerContact.customer_id).filter(
                    models.CustomerContact.kind == "email", ilike(models.CustomerContact.value, value))),
            ))
        elif key == "age":
            # "30", "20-30", "30+" or "<25"
            text = value.translate(BN_DIGITS).replace(" ", "")
            m_range = re.fullmatch(r"(\d{1,3})-(\d{1,3})", text)
            if m_range:
                query = query.filter(models.Customer.age.between(int(m_range.group(1)), int(m_range.group(2))))
            elif re.fullmatch(r"\d{1,3}\+", text):
                query = query.filter(models.Customer.age >= int(text[:-1]))
            elif re.fullmatch(r"<\d{1,3}", text):
                query = query.filter(models.Customer.age < int(text[1:]))
            elif text.isdigit():
                query = query.filter(models.Customer.age == int(text))
        elif key in ("date_of_birth", "marriage_date"):
            if ".." in value:
                lower, upper = value.split("..", 1)
                # MM-DD..MM-DD is an annual birthday/anniversary window.
                annual_lower, annual_upper = lower, upper
                annual_range = bool(re.fullmatch(r"\d{2}-\d{2}", lower) and re.fullmatch(r"\d{2}-\d{2}", upper))
                try:
                    lower = datetime.fromisoformat(f"2024-{lower}" if annual_range else lower).date().isoformat() if lower else "0001-01-01"
                    upper = datetime.fromisoformat(f"2024-{upper}" if annual_range else upper).date().isoformat() if upper else "9999-12-31"
                except ValueError:
                    raise HTTPException(status_code=400, detail="সঠিক তারিখের সীমা দিন")
                if lower > upper and not annual_range:
                    raise HTTPException(status_code=400, detail="শেষের তারিখ শুরুর তারিখের আগে হতে পারে না")
                def date_matches(column):
                    conditions = []
                    for alias in _DATE_FIELD_KEYS[key]:
                        raw_date = func.trim(column[alias].as_string())
                        date_text = case(
                            (raw_date.op("~")(r"^\d{4}-\d{2}-\d{2}"), func.substr(raw_date, 1, 10)),
                            (raw_date.op("~")(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{4}$"),
                             func.regexp_replace(raw_date, r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", r"\3") + "-" +
                             func.lpad(func.regexp_replace(raw_date, r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", r"\2"), 2, "0") + "-" +
                             func.lpad(func.regexp_replace(raw_date, r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", r"\1"), 2, "0")),
                            else_=None,
                        )
                        if annual_range:
                            month_day = func.substr(date_text, 6, 5)
                            conditions.append(month_day.between(annual_lower, annual_upper) if annual_lower <= annual_upper else or_(month_day >= annual_lower, month_day <= annual_upper))
                        else:
                            conditions.append(date_text.between(lower, upper))
                    return or_(*conditions)
                query = query.filter(or_(
                    date_matches(models.Customer.extra_data),
                    exists().where(models.Registration.customer_id == models.Customer.id, date_matches(models.Registration.data)),
                    exists().where(models.Task.customer_id == models.Customer.id, date_matches(models.Task.manual_lead_data)),
                ))
            else:
                query = query.filter(_date_in_data(key, value))
        elif key == "stage":
            query = query.filter(func.coalesce(_latest_followup_stage(), models.Customer.stage) == value)
        elif key == "program":
            query = query.filter(or_(
                models.Customer.id.in_(db.query(models.Registration.customer_id).join(
                    models.Project, models.Project.id == models.Registration.project_id).filter(ilike(models.Project.name, value))),
                models.Customer.id.in_(db.query(models.GuestProgramEntry.customer_id).filter(ilike(models.GuestProgramEntry.program_name, value))),
            ))
        elif key == "communicator":
            # a user id from the dropdown (or a name typed by hand)
            people = db.query(models.User.id).filter(or_(models.User.id == value, ilike(models.User.name, value)))
            query = query.filter(models.Customer.id.in_(
                db.query(models.Task.customer_id).filter(models.Task.assigned_to.in_(people))))
        elif key == "created":
            # "2026-10-01" or "2026-10-01..2026-10-31"
            parts = [p.strip() for p in value.split("..")]
            try:
                start = datetime.fromisoformat(parts[0][:10])
                end = datetime.fromisoformat(parts[-1][:10]) + timedelta(days=1)
            except ValueError:
                continue
            query = query.filter(models.Customer.created_at >= start, models.Customer.created_at < end)
        elif key.startswith("x:"):
            field = key[2:][:120]
            query = query.filter(ilike(models.Customer.extra_data[field].as_string(), value))
    return query


@router.get("", response_model=list[schemas.CustomerOut], dependencies=[Depends(require_customer_access)])
def list_customers(
    response: Response,
    q: str = "",
    filters: str = Query("", max_length=4000),
    stage: str = "",
    location: str = "",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    sort: str = "updated:desc",
    limit: int = Query(30, ge=1, le=200),
    cursor: Optional[str] = None,
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """One page of guest profiles, cursor-paged (X-Next-Cursor) so it stays
    instant at any table size; X-Total-Count is capped / estimated."""
    query = db.query(models.Customer)
    # a group admin lists every guest (another group's read only); others only their own scope
    scope = permissions.customer_view_clause(db, current_user)
    if scope is not None:  # only guests linked to the user's groups (or shared globally)
        query = query.filter(scope)
    term = q.strip()
    field_filters = {}
    if filters:
        import json as _json
        try:
            parsed = _json.loads(filters)
            field_filters = {str(k): v for k, v in parsed.items()} if isinstance(parsed, dict) else {}
        except ValueError:
            field_filters = {}
    filtered = bool(term or stage or location or date_from or date_to or scope is not None
                    or any(str(v or "").strip() for v in field_filters.values()))
    # another group's guests (read only for a group admin): only their identity can be searched / filtered — a
    # search or filter on sheet / task / follow-up data must never find them (user's rule: that data stays in its group)
    own_scope = permissions.customer_scope_clause(db, current_user) if scope is None else None
    if term:
        search = customer_search_filter(db, term)
        query = query.filter(search if own_scope is None else or_(and_(own_scope, search), _identity_search(term)))
    if own_scope is not None and (field_filters or stage):
        query = query.filter(own_scope)
    if field_filters:
        query = _apply_field_filters(db, query, field_filters)
    if stage:
        # the list shows the latest follow-up stage first, then the profile's stage —
        # filter on the same value the row displays
        query = query.filter(func.coalesce(_latest_followup_stage(), models.Customer.stage) == stage)
    if location:
        query = query.filter(models.Customer.location.ilike(f"%{location.strip()}%"))
    if date_from:
        query = query.filter(models.Customer.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(models.Customer.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    if not cursor:  # total only with page 1
        set_total(response, query, capped=True, estimate_table=None if filtered else "customers")
    columns, desc = CUSTOMER_SORTS.get(sort, CUSTOMER_SORTS["updated:desc"])
    customers = keyset_page(query, response, columns, desc=desc, limit=limit, cursor=cursor, offset=offset)
    customer_ids = [c.id for c in customers]
    latest_stage_by_customer: dict[str, str] = {}
    counts: dict[str, int] = {}
    if customer_ids:
        followups = (
            db.query(models.CustomerFollowUp.customer_id, models.CustomerFollowUp.stage)
            .filter(models.CustomerFollowUp.customer_id.in_(customer_ids))
            .order_by(models.CustomerFollowUp.customer_id, models.CustomerFollowUp.updated_at.desc())
            .all()
        )
        for customer_id, fstage in followups:
            if customer_id not in latest_stage_by_customer and fstage:
                latest_stage_by_customer[customer_id] = fstage
        counts = dict(
            # count(*) → answered from the customer_id index alone (index-only scan)
            db.query(models.Registration.customer_id, func.count())
            .filter(models.Registration.customer_id.in_(customer_ids))
            .group_by(models.Registration.customer_id)
            .all()
        )
    last = _last_assignments(db, customer_ids)
    derived = _derived_age_stage(db, customers)
    full = set(customer_ids) if own_scope is None else _full_access_ids(db, current_user, customer_ids, own_scope)
    rows = []
    for c in customers:
        row = _to_out(db, c, latest_stage_by_customer.get(c.id, "") or derived[c.id][1], *last.get(c.id, (None, None)),
                      programs_count=counts.get(c.id, 0), age_override=derived[c.id][0])
        rows.append(row if c.id in full else _view_only(row))
    return rows


def _identity_search(term: str):
    """Search on who the guest is (name / mobile / e-mail) only — for other groups' guests."""
    term = term.strip()
    digits = re.sub(r"\D", "", term.translate(BN_DIGITS))
    conds = [models.Customer.full_name.ilike(f"%{term}%"), models.Customer.email.ilike(f"%{term}%")]
    if len(digits) >= 4:
        conds.append(models.Customer.mobile.like(f"%{digits.lstrip('0') or digits}%"))
    return or_(*conds)


def _full_access_ids(db: Session, user: models.User, ids: list[str], own_scope) -> set[str]:
    """Of these guests, the ones this person may fully work with (own group / global / assigned / own entry)."""
    if not ids:
        return set()
    full = {cid for (cid,) in db.query(models.Customer.id).filter(models.Customer.id.in_(ids), own_scope).all()}
    full |= {cid for (cid,) in db.query(models.Task.customer_id).filter(
        models.Task.customer_id.in_(ids), or_(models.Task.assigned_to == user.id, models.Task.created_by == user.id)).all()}
    return full


def _view_only(out: schemas.CustomerOut) -> schemas.CustomerOut:
    """Another group's guest, read only: who the guest is — never the data that came from that group's sheets,
    tasks or follow-ups (extra fields, stage, problem / remarks, follow-up dates, who it is assigned to, programs)."""
    return out.model_copy(update={
        "stage": "", "customer_problem": "", "executive_remarks": "", "first_following_date": None,
        "next_following_date": None, "last_assigned_comm_name": None, "last_assigned_at": None,
        "extra_data": {}, "programs_count": 0, "access": "view",
    })


def _last_assignments(db: Session, customer_ids: list[str]) -> dict[str, tuple[str | None, datetime | None]]:
    """Batched `_get_last_assignment_summary` for one page (2 queries, not 2×N)."""
    out: dict[str, tuple[str | None, datetime | None]] = {}
    if not customer_ids:
        return out
    q = (
        db.query(models.Task.customer_id, models.User.name, models.Task.assigned_at)
        .join(models.User, models.User.id == models.Task.assigned_to)
        .filter(models.Task.customer_id.in_(customer_ids), models.Task.assigned_at.isnot(None))
        .order_by(models.Task.customer_id, models.Task.assigned_at.desc(), models.Task.created_at.desc())
    )
    if db.get_bind().dialect.name == "postgresql":
        q = q.distinct(models.Task.customer_id)  # one row per guest, not their whole task history
    rows = q.all()
    for cid, name, at in rows:
        out.setdefault(cid, (name, at))
    missing = [cid for cid in customer_ids if cid not in out]
    if missing:
        for cid, name, at in (
            db.query(models.CustomerFollowUp.customer_id, models.User.name, models.CustomerFollowUp.created_at)
            .join(models.User, models.User.id == models.CustomerFollowUp.assigned_to)
            .filter(models.CustomerFollowUp.customer_id.in_(missing))
            .order_by(models.CustomerFollowUp.customer_id, models.CustomerFollowUp.created_at.desc())
            .all()
        ):
            out.setdefault(cid, (name, at))
    return out


@router.post("", response_model=schemas.CustomerOut, dependencies=[Depends(require_customer_edit_access)])
def create_customer(payload: schemas.CustomerCreate, db: Session = Depends(get_db),
                    current_user: models.User = Depends(get_current_user)):
    if not payload.mobile.strip():
        raise HTTPException(status_code=400, detail="মোবাইল নম্বর আবশ্যক")
    if error := contact_keys.contact_error(phone=payload.mobile, email=payload.email):
        raise HTTPException(status_code=400, detail=error)
    data = payload.model_dump()
    group_id = permissions.actor_group_id(db, current_user, data.pop("group_id", None))
    customer = models.Customer(**data)
    db.add(customer)
    db.flush()
    permissions.link_customer(db, customer.id, group_id)  # the creator's group sees it
    db.commit()
    db.refresh(customer)
    return _to_out(db, customer)


def _visible_history(db: Session, current_user: models.User, customer_id: str):
    """This guest's registrations and tasks the user may see: other groups'
    events and other groups' leads stay invisible — completed work included
    (group data isolation: each group sees only its own entries)."""
    regs_q = (
        db.query(models.Registration)
        .options(selectinload(models.Registration.project).selectinload(models.Project.form_fields))
        .filter(models.Registration.customer_id == customer_id)
    )
    tasks_q = db.query(models.Task)
    hidden = permissions.hidden_project_ids_subquery(db, current_user)
    if hidden is not None:
        ids = sorted(permissions.event_group_ids(db, current_user) or [])
        regs_q = regs_q.filter(models.Registration.project_id.not_in(hidden))
        tasks_q = tasks_q.filter(or_(
            and_(models.Task.project_id.is_not(None), models.Task.project_id.not_in(hidden)),
            and_(models.Task.project_id.is_(None), or_(
                models.Task.group_id.in_(ids) if ids else false(),
                models.Task.group_id.is_(None),
                models.Task.assigned_to == current_user.id,
                models.Task.created_by == current_user.id,  # own entries (same as the করণীয় list)
            )),
        ))
    return regs_q, tasks_q


def _visible_program_entries(db: Session, current_user: models.User, customer_id: str):
    """Programs added to a guest by hand, limited to the viewer's groups: an
    entry for another group's event, or one typed in by a member of another
    group only, stays hidden (group data isolation)."""
    q = db.query(models.GuestProgramEntry).filter(models.GuestProgramEntry.customer_id == customer_id)
    return scope_program_entries(db, current_user, q)


def saved_program_names(db: Session, current_user: models.User) -> list[str]:
    """Names typed under "অন্যান্য (Other)" before (programs without an app program), one spelling each (the most
    used), within the viewer's group rule — the profile's program dropdown offers them, so the same program is picked
    again instead of typed a new way."""
    rows = (scope_program_entries(db, current_user, db.query(models.GuestProgramEntry))
            .filter(models.GuestProgramEntry.project_id.is_(None), models.GuestProgramEntry.program_name != "")
            .with_entities(models.GuestProgramEntry.program_name, func.count(models.GuestProgramEntry.id))
            .group_by(models.GuestProgramEntry.program_name).all())
    best: dict[str, tuple[int, str]] = {}  # casefold -> (uses of this spelling, spelling)
    for name, count in rows:
        clean = " ".join(str(name).split())
        if clean and (clean.casefold() not in best or int(count) > best[clean.casefold()][0]):
            best[clean.casefold()] = (int(count), clean)
    return sorted((spelling for _, spelling in best.values()), key=str.casefold)


def same_program_name(db: Session, current_user: models.User, name: str) -> str:
    """A typed name that only differs in case / spaces from a saved one becomes that saved spelling."""
    key = name.casefold()
    for saved in saved_program_names(db, current_user):
        if saved.casefold() == key:
            return saved
    return name


def scope_program_entries(db: Session, current_user: models.User, q):
    """The group rule of hand-added programs on any GuestProgramEntry query (also the program-wise sheets)."""
    hidden = permissions.hidden_project_ids_subquery(db, current_user)
    if hidden is None:
        return q
    ids = sorted(permissions.event_group_ids(db, current_user) or [])
    members = db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id.in_(ids)) if ids else None
    return q.filter(or_(
        and_(models.GuestProgramEntry.project_id.is_not(None), models.GuestProgramEntry.project_id.not_in(hidden)),
        and_(models.GuestProgramEntry.project_id.is_(None), or_(
            models.GuestProgramEntry.created_by == current_user.id,
            models.GuestProgramEntry.created_by.is_(None),
            models.GuestProgramEntry.created_by.in_(members) if members is not None else false(),
        )),
    ))


_REMARK_KEYS = {"remark", "remarks", "comment", "comments", "problem", "customerproblem", "মন্তব্য", "সমস্যা"}
_CONTACT_KEYS = {"fullname", "name", "mobile", "phone", "email"}


def _norm_key(value: object) -> str:
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


def _registration_labels(reg: models.Registration) -> dict[str, str]:
    return {f.key: f.label for f in (reg.project.form_fields if reg.project else [])}


def _registration_details(reg: models.Registration) -> dict[str, str]:
    """What the guest wrote on the form (label → value), contact fields left
    out — they are in the header already."""
    labels = _registration_labels(reg)
    out: dict[str, str] = {}
    for key, value in (reg.data or {}).items():
        if value in (None, "", False) or _norm_key(key) in _CONTACT_KEYS:
            continue
        out[labels.get(key, key)] = str(value)
    return out


def _registration_remark(reg: models.Registration) -> str:
    labels = _registration_labels(reg)
    for key, value in (reg.data or {}).items():
        if value and (_norm_key(key) in _REMARK_KEYS or _norm_key(labels.get(key, "")) in _REMARK_KEYS
                      or any(word in str(labels.get(key, "")).lower() for word in ("remark", "মন্তব্য"))):
            return str(value)
    return ""


_NOTE_KEYS = {"remarks", "remark", "problem", "customerproblem", "description", "details", "comment", "comments",
              "note", "মন্তব্য", "সমস্যা"}
_DEFAULT_DESCRIPTIONS = {"", "manually entered lead", "scheduled customer follow-up"}


def _submitted_note(db: Optional[Session], task: models.Task) -> str:
    """The remark / problem / description given when the lead came in (event
    form, manual lead entry, social or partner lead) — for a follow-up task,
    the one of the lead it follows."""
    if task.registration is not None:
        note = _registration_remark(task.registration)
        if note:
            return note
    source = task
    if not task.manual_lead_data and task.root_task_id and task.root_task_id != task.id:
        source = task.root_task or (db.get(models.Task, task.root_task_id) if db is not None else None) or task
    for key, value in (source.manual_lead_data or {}).items():
        if value and isinstance(value, (str, int, float)) and _norm_key(key) in {_norm_key(k) for k in _NOTE_KEYS}:
            return str(value)
    if not source.followup_id and source.registration_id is None:
        description = (source.description or "").strip()
        if description.lower() not in _DEFAULT_DESCRIPTIONS:
            return description
    return ""


def _lead_id(task: models.Task) -> str:
    """Id of the All Leads card a task belongs to (registration or root lead)."""
    if task.registration_id:
        return f"reg-{task.registration_id}"
    return f"task-{task.root_task_id or task.id}"


def _may_edit_followup(db: Session, user: models.User, task: models.Task) -> bool:
    """The follow-up's communicator, an admin of its group — or, for a task
    without a group (global), anyone who may assign tasks."""
    from .tasks import _can_manage_task, _task_group_id

    if task.assigned_to == user.id or _can_manage_task(db, user, task, "tasks.assign"):
        return True
    return not _task_group_id(db, task) and permissions.has_perm(db, user, "tasks.assign")


def _payment_out(reg: models.Registration) -> Optional[dict[str, Any]]:
    payments = sorted(reg.payments or [], key=lambda p: (p.updated_at or p.created_at), reverse=True)
    if not payments:
        return None
    p = payments[0]
    return {
        "amount": p.amount, "currency": p.currency or "BDT", "status": p.status,
        "method": p.card_type or "", "transaction_id": p.tran_id, "bank_transaction_id": p.bank_tran_id or "",
        "val_id": p.val_id or "", "paid_at": (p.updated_at or p.created_at),
    }


def _guest_leads(db: Session, regs: list, tasks: list, user: Optional[models.User] = None) -> list[schemas.GuestLeadOut]:
    customer_ids = {r.customer_id for r in regs} | {t.customer_id for t in tasks}
    merged: dict[str, models.LeadMerge] = {}
    for cid in customer_ids:
        if cid:
            merged.update(lead_tools.merged_sources(db, cid))
    reg_tasks = {t.registration_id: t.id for t in sorted(tasks, key=lambda t: t.id)
                 if t.registration_id and not t.followup_id}
    entry_ids = {r.entered_by for r in regs if r.entered_by}
    entry_names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_(entry_ids)).all()) if entry_ids else {}
    leads = [
        schemas.GuestLeadOut(
            id=f"reg-{r.id}", kind="EVENT", source=r.project.name if r.project else "Event",
            date=r.created_at, reg_id=r.reg_id or "",
            entered_by=entry_names.get(r.entered_by, "") or "",
            data={**{k: v for k, v in _labelled(r).items()}},
            payment=_payment_out(r),
            task_id=reg_tasks.get(r.id),
            can_edit=bool(user) and lead_tools.can_edit_lead(db, user, "reg", r),
        )
        for r in regs if f"reg-{r.id}" not in merged
    ]
    for t in tasks:
        # "নতুন ফলোআপ" on the profile = a lead of its own (user, 23 Dec 2026); the next ones of a lead stay under that lead
        if t.followup_id and t.root_task_id == t.id and not t.registration_id:
            fields = {"ফলোআপের তারিখ": t.due_date.strftime("%d/%m/%Y") if t.due_date else "", "স্টেজ": t.stage,
                      "দায়িত্বে": t.assignee.name if t.assignee else "", "ফলোআপের মন্তব্য": t.description}
            leads.append(schemas.GuestLeadOut(
                id=f"task-{t.id}", kind="FOLLOWUP", source="নতুন ফলোআপ", date=t.created_at,
                entered_by=t.creator.name if t.creator else "", data={k: v for k, v in fields.items() if v}, task_id=t.id))
            continue
        if t.registration_id or t.followup_id or not (t.manual_lead_data or t.title.startswith("Partner lead")):
            continue
        if f"task-{t.id}" in merged:
            continue
        data = dict(t.manual_lead_data or {})
        labels = data.pop("manual_field_labels", {}) or {}
        source = str(data.get("source") or "")
        kind = "SOCIAL" if source in ("Messenger", "WhatsApp") else "PARTNER" if t.title.startswith("Partner lead") else "MANUAL"
        imported_sheet_name = str(data.get("imported_sheet_name") or "").strip()
        if kind == "PARTNER" and t.description:
            data.setdefault("note", t.description)
        leads.append(schemas.GuestLeadOut(
            id=f"task-{t.id}", kind=kind,
            source=(imported_sheet_name if imported_sheet_name else
                    {"SOCIAL": f"Social ({source})", "PARTNER": "Partner API", "MANUAL": "Manual Lead Entry"}[kind]),
            date=t.created_at, entered_by=t.creator.name if t.creator else "",
            data={str(labels.get(k, k)): str(v) for k, v in data.items() if v not in (None, "") and k != "source"},
            task_id=t.id,
            can_edit=bool(user) and bool(t.manual_lead_data) and lead_tools.can_edit_lead(db, user, "task", t),
        ))
    for lead in leads:
        # each lead merged into this one, with its data as it was (the "(মার্জ)" fields' view button)
        lead.merges = [
            {"lead": row.source_lead, "merged_at": row.merged_at.isoformat() if row.merged_at else "",
             "data": {str(k): str(v) for k, v in (row.source_data or {}).items()}}
            for row in sorted(merged.values(), key=lambda r: r.id) if row.target_lead == lead.id
        ]
        lead.merged_from = [
            f"{', '.join(list((row.source_data or {}).values())[:1]) or row.source_lead} · "
            f"{row.merged_at.strftime('%d/%m/%Y') if row.merged_at else ''}"
            for row in merged.values() if row.target_lead == lead.id
        ]
    return sorted(leads, key=lambda lead: lead.date.replace(tzinfo=None), reverse=True)


def _labelled(reg: models.Registration) -> dict[str, str]:
    labels = _registration_labels(reg)
    return {labels.get(k, k): str(v) for k, v in (reg.data or {}).items() if v not in (None, "", False)}


@router.patch("/{customer_id}/followup-date", response_model=schemas.GuestOpenTask | dict)
def change_followup_date(customer_id: str, payload: schemas.FollowupDateUpdate, db: Session = Depends(get_db),
                         current_user: models.User = Depends(get_current_user)):
    """Move a scheduled (still pending) follow-up to another date — its
    communicator or anyone who may assign the task."""
    from .tasks import _can_manage_task

    customer = _get_or_404(db, customer_id, current_user)
    task = db.query(models.Task).filter(
        models.Task.id == payload.task_id, models.Task.customer_id == customer.id,
        models.Task.followup_id.is_not(None), models.Task.status != "completed",
    ).first()
    if task is None:
        raise HTTPException(status_code=404, detail="বাকি ফলোআপ পাওয়া যায়নি")
    if not _may_edit_followup(db, current_user, task):
        raise HTTPException(status_code=403, detail="এই ফলোআপের তারিখ বদলানোর অনুমতি নেই")
    new_date = payload.date.replace(tzinfo=None) if payload.date.tzinfo else payload.date
    task.due_date = new_date
    followup = db.get(models.CustomerFollowUp, task.followup_id)
    if followup is not None:
        followup.scheduled_at = new_date
    # the contact that scheduled it shows the new date too
    source = db.query(models.Task).filter(
        models.Task.customer_id == customer.id, models.Task.status == "completed",
        or_(models.Task.id == task.root_task_id, models.Task.root_task_id == task.root_task_id),
        models.Task.next_following_date.is_not(None),
    ).order_by(models.Task.completed_at.desc()).first() if task.root_task_id else None
    if source is not None:
        source.next_following_date = new_date
    if customer.followup_active is not False:
        customer.next_following_date = new_date
    db.commit()
    return {"ok": True, "task_id": task.id, "date": new_date}


def _task_program(task: models.Task) -> str:
    if task.project is not None:
        return task.project.name or ""
    source_task = task
    if task.root_task_id and task.root_task_id != task.id:
        source_task = task.root_task or source_task
        if source_task.project is not None:
            return source_task.project.name or ""
    sheet_name = str((source_task.manual_lead_data or {}).get("imported_sheet_name") or "").strip()
    if sheet_name:
        return sheet_name
    source = str((task.manual_lead_data or {}).get("source") or "")
    return source or ("Manual Lead" if task.manual_lead_data else "")


@router.get("/{customer_id}/progress", dependencies=[Depends(require_customer_access)])
def get_customer_progress(customer_id: str, db: Session = Depends(get_db),
                          current_user: models.User = Depends(get_current_user)):
    """অগ্রগতি tab: every lead of the guest with its whole contact / follow-up flow (scheduled ones included).
    Same scope as the profile's history; another group's admin (read-only profile) gets nothing."""
    from .. import guest_tree

    _customer, access = _get_for_view(db, customer_id, current_user)
    if access != "full":
        return {"leads": [], "other": [], "view_only": True}
    return guest_tree.build(db, customer_id, current_user)


@router.get("/{customer_id}/profile", response_model=schemas.GuestProfileOut, dependencies=[Depends(require_customer_access)])
def get_customer_profile(customer_id: str, db: Session = Depends(get_db),
                         current_user: models.User = Depends(get_current_user)):
    """Everything the guest profile shows in one call: personal info, programs
    (registrations + attendance), the read-only follow-up timeline built from
    registrations and completed tasks, and the current plan (open task).
    Another group's admin ("view"): the profile read only — no follow-up history / open follow-ups / plan, nothing
    editable (user's rule: edit + follow-up only for the guest's group admin and the person it is assigned to)."""
    customer, access = _get_for_view(db, customer_id, current_user)
    out = _full_profile(db, customer, customer_id, current_user)
    out.access = access
    out.is_global = permissions.is_customer_global(db, customer_id)
    out.can_edit = access == "full" and permissions.may_edit_customer(db, current_user, customer_id)
    if access != "full":
        # identity only: no follow-ups, no sheet / task / program / lead data of the guest's group (user's rule)
        out.guest = _view_only(out.guest)
        out.timeline, out.open_tasks, out.leads, out.programs, out.program_summary = [], [], [], [], []
        out.program_notes = []
        out.applied = out.attended = 0
        out.plan = schemas.GuestPlanOut(followup_active=out.plan.followup_active)
    return out


def _guest_communicator(open_tasks: list, tasks: list) -> str:
    """The guest's communicator: the assignee of the first open task, else of the newest task that had one."""
    for t in open_tasks:
        if t.assignee:
            return t.assignee.name or ""
    def _key(t):
        when = t.assigned_at or t.completed_at or t.created_at
        return when.replace(tzinfo=None) if when else datetime.min
    for t in sorted((t for t in tasks if t.assignee), key=_key, reverse=True):
        return t.assignee.name or ""
    return ""


def _full_profile(db: Session, customer: models.Customer, customer_id: str, current_user: models.User) -> schemas.GuestProfileOut:
    regs_q, tasks_q = _visible_history(db, current_user, customer_id)
    regs = regs_q.order_by(models.Registration.created_at.desc()).all()
    tasks = (
        tasks_q.options(selectinload(models.Task.project), selectinload(models.Task.assignee))
        .filter(models.Task.customer_id == customer_id)
        .all()
    )
    task_ids = [t.id for t in tasks]
    call_seconds: dict[int, int] = {}
    call_received: dict[int, bool] = {}
    if task_ids:
        for task_id, seconds, answered in (
            db.query(
                models.CallLog.task_id,
                func.coalesce(func.sum(models.CallLog.duration_seconds), 0),
                func.max(case((models.CallLog.received.is_(True), 1), else_=0)),
            )
            .filter(models.CallLog.task_id.in_(task_ids))
            .group_by(models.CallLog.task_id)
            .all()
        ):
            call_seconds[task_id] = int(seconds or 0)
            call_received[task_id] = bool(answered)

    timeline: list[schemas.GuestTimelineEntry] = [
        schemas.GuestTimelineEntry(
            id=f"reg-{r.id}",
            type="REGISTRATION",
            date=r.created_at,
            program=r.project.name if r.project else "",
            notes=_registration_remark(r) if r.complete is not False else "Registration incomplete (payment pending)",
            details=_registration_details(r),
        )
        for r in regs
    ]
    for t in tasks:
        if t.status != "completed" or t.completed_at is None:
            continue
        timeline.append(schemas.GuestTimelineEntry(
            id=f"task-{t.id}",
            type="FOLLOWUP" if t.followup_id else "INITIAL_CONTACT",
            date=t.completed_at,
            program=_task_program(t),
            stage=t.stage or "",
            notes=t.customer_problem or "",
            remarks=t.executive_remarks or "",
            call_seconds=call_seconds.get(t.id, 0),
            next_followup_date=t.next_following_date,
            next_followup_remarks=t.followup_reason or "",
            drop_reason=t.drop_reason or "",
            by=t.assignee.name if t.assignee else "",
            task_id=t.id,
            assigned_at=t.assigned_at,
            call_received=call_received.get(t.id),
            extra=dict(t.followup_extra_data or {}),
            due_date=t.due_date,
            submitted_note=_submitted_note(db, t),
        ))

    from .tasks import _can_manage_task  # noqa: F811

    pending_followups = {
        (t.root_task_id or t.id): t for t in tasks if t.followup_id and t.status != "completed"
    }
    for entry in timeline:
        if entry.task_id is None:
            continue
        source = next((t for t in tasks if t.id == entry.task_id), None)
        nxt = pending_followups.get((source.root_task_id or source.id)) if source else None
        if source is not None:
            entry.lead_id = _lead_id(source)
        if nxt is not None and entry.next_followup_date:
            entry.followup_task_id = nxt.id
            entry.can_edit_followup = _may_edit_followup(db, current_user, nxt)
        if source is not None and source.status == "completed":
            entry.can_edit_form = lead_tools.filled_by(db, source) == current_user.id
            entry.executive_remarks = source.executive_remarks or ""

    def _when(entry):
        value = entry.date
        return value.replace(tzinfo=None) if value.tzinfo else value

    timeline.sort(key=_when, reverse=True)

    open_tasks = sorted(
        (t for t in tasks if t.status != "completed"),
        key=lambda t: ((t.due_date or t.created_at).replace(tzinfo=None), t.id),
    )
    open_task = open_tasks[0] if open_tasks else None
    last_contact = next((e for e in timeline if e.type != "REGISTRATION"), None)
    # the header's "Next follow-up": the pending follow-up closest to today —
    # the nearest one from today on, else (all past) the oldest overdue one
    active = customer.followup_active is not False
    from .tasks import _today_bounds
    today_start, _end = _today_bounds()
    pending = sorted(
        (t for t in tasks if t.followup_id and t.status != "completed" and t.due_date),
        key=lambda t: t.due_date.replace(tzinfo=None),
    )
    upcoming = [t for t in pending if t.due_date.replace(tzinfo=None) >= today_start]
    nearest = (upcoming or pending or [None])[0]
    plan = schemas.GuestPlanOut(
        followup_active=active,
        next_followup_date=(nearest.due_date if nearest else customer.next_following_date) if active else None,
        next_followup_remarks=((nearest.description or "") if nearest else (last_contact.next_followup_remarks if last_contact else "")) if active else "",
        # shown at the top of the profile (user, 19 Dec 2026): the communicator of the open task, else of the
        # latest task that had one (only tasks this person may see)
        communicator=_guest_communicator(open_tasks, tasks),
        open_task_id=open_task.id if open_task else None,
        open_task_tab=("followups" if open_task.followup_id else ("unassigned" if not open_task.assigned_to else "pending")) if open_task else "",
    )
    programs = [_registration_program(r) for r in regs] + [
        _manual_program(e) for e in _visible_program_entries(db, current_user, customer_id)
        .options(selectinload(models.GuestProgramEntry.project), selectinload(models.GuestProgramEntry.creator)).all()
    ]
    programs.sort(key=lambda p: p.applied_at.replace(tzinfo=None), reverse=True)
    from .tasks import _can_manage_task

    from .tasks import _today_bounds

    # a scheduled follow-up opens (here and in the task list) on its date —
    # not the moment the previous contact is completed
    _start, end_of_today = _today_bounds()
    open_rows = []
    for t in open_tasks:
        if not t.customer_id:
            continue
        if t.followup_id and t.due_date and t.due_date.replace(tzinfo=None) >= end_of_today:
            continue
        open_rows.append(schemas.GuestOpenTask(
            id=t.id,
            type="FOLLOWUP" if t.followup_id else "INITIAL_CONTACT",
            program=_task_program(t),
            lead_id=_lead_id(t),
            created_at=t.created_at,
            due_date=t.due_date,
            assigned_to=t.assigned_to,
            assignee_name=t.assignee.name if t.assignee else "",
            assigned_at=t.assigned_at,
            submitted_note=_submitted_note(db, t),
            can_complete=t.assigned_to == current_user.id or _can_manage_task(db, current_user, t, "tasks.assign"),
            pending_plan=(t.description or "") if t.followup_id else "",
            stage=t.stage or "",
            customer_problem=t.customer_problem or "",
            next_following_date=t.next_following_date,
            followup_reason=t.followup_reason or "",
            drop_reason=t.drop_reason or "",
        ))

    last_assigned_comm_name, last_assigned_at = _get_last_assignment_summary(db, customer_id)
    derived_age, derived_stage = _derived_age_stage(db, [customer])[customer.id]
    return schemas.GuestProfileOut(
        guest=_to_out(db, customer, derived_stage, last_assigned_comm_name=last_assigned_comm_name,
                      last_assigned_at=last_assigned_at, programs_count=len(regs), age_override=derived_age),
        programs=programs,
        timeline=timeline,
        open_tasks=open_rows,
        leads=_guest_leads(db, regs, tasks, current_user),
        program_summary=_program_summary(programs),
        program_notes=_program_notes(db, current_user, customer_id),
        plan=plan,
        applied=len(programs),
        attended=sum(1 for p in programs if p.attended),
    )


@router.patch("/{customer_id}/registrations/{registration_id}/attendance", response_model=schemas.GuestProgramOut)
def set_attendance(customer_id: str, registration_id: int, payload: schemas.AttendanceUpdate,
                   db: Session = Depends(get_db), current_user: models.User = Depends(require_customer_attendance_access)):
    _get_or_404(db, customer_id, current_user)
    regs_q, _ = _visible_history(db, current_user, customer_id)
    reg = regs_q.filter(models.Registration.id == registration_id).first()
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")
    reg.attended = payload.attended
    if not payload.attended:
        reg.attend_count = 0
    else:
        reg.attend_count = max(1, payload.attend_count if payload.attend_count is not None else int(reg.attend_count or 0))
    db.commit()
    return _registration_program(reg)


def _registration_program(reg: models.Registration) -> schemas.GuestProgramOut:
    return schemas.GuestProgramOut(
        key=f"reg-{reg.id}", source="REGISTRATION",
        registration_id=reg.id, reg_id=reg.reg_id or "", project_id=reg.project_id,
        project_name=reg.project.name if reg.project else "", applied_at=reg.program_date or reg.created_at,
        complete=reg.complete is not False, attended=bool(reg.attended), attend_count=int(reg.attend_count or 0),
        added_at=reg.created_at,
    )


def _manual_program(entry: models.GuestProgramEntry) -> schemas.GuestProgramOut:
    return schemas.GuestProgramOut(
        key=f"man-{entry.id}", source="MANUAL", entry_id=entry.id, project_id=entry.project_id,
        project_name=entry.program_name or (entry.project.name if entry.project else ""),
        program_type=entry.program_type or "", fee=entry.fee, session_no=entry.session_no,
        applied_at=entry.program_date or entry.created_at,
        attended=bool(entry.attended), attend_count=int(entry.attend_count or 0),
        note=entry.note or "", added_by=entry.creator.name if entry.creator else "", added_at=entry.created_at,
    )


def _program_summary(programs: list) -> list[schemas.ProgramSummary]:
    """Group by program name (case-insensitive): times attended and how often
    the guest registered / was listed but did not attend."""
    groups: dict[str, schemas.ProgramSummary] = {}
    for p in programs:
        name = (p.project_name or "—").strip()
        row = groups.setdefault(name.lower(), schemas.ProgramSummary(program=name))
        row.entries += 1
        if p.source == "REGISTRATION":
            row.registered += 1
        if p.attended:
            row.attended_entries += 1
            row.times_attended += max(1, p.attend_count)
        else:
            row.not_attended += 1
    return sorted(groups.values(), key=lambda r: (-r.entries, r.program.lower()))


def _manual_entry_or_404(db: Session, customer_id: str, entry_id: int) -> models.GuestProgramEntry:
    entry = db.query(models.GuestProgramEntry).filter(
        models.GuestProgramEntry.id == entry_id, models.GuestProgramEntry.customer_id == customer_id,
    ).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="প্রোগ্রামের এন্ট্রি পাওয়া যায়নি")
    return entry


def _apply_attendance(entry: models.GuestProgramEntry, attended: bool, count: Optional[int]) -> None:
    entry.attended = attended
    entry.attend_count = 0 if not attended else max(1, count if count is not None else int(entry.attend_count or 0))


def program_types(db: Session) -> list[str]:
    """প্রোগ্রামের ধরন = the follow-up form's পরামর্শ (Suggestion) list — one editable list (followup_options, edit:
    stages.manage), the same as the team's sheet column (Quantum Method Course, Associate Total Fitness, …)."""
    from .. import followup_options
    return followup_options.get(db)["suggestion"]


def program_type_sheet_types(db: Session) -> list[tuple[str, bool]]:
    """Every program type that has a sheet: the list now (in its order), then types removed from the list (kept —
    user's rule: deleting a type never deletes its sheet) and types still on entries. (type, still in the list)."""
    from .. import followup_options
    now = program_types(db)
    seen = {t.casefold() for t in now}
    out = [(t, True) for t in now]
    used = [r[0] for r in db.query(models.GuestProgramEntry.program_type).filter(
        models.GuestProgramEntry.program_type != "").distinct()]
    for t in followup_options.removed_types(db) + sorted(used, key=str.casefold):
        if t and t.casefold() not in seen:
            seen.add(t.casefold())
            out.append((t, False))
    return out


def clean_program_type(db: Session, value: Optional[str], current: str = "") -> str:
    """A value of program_types(). A type later removed from the list may stay on an entry it is already on."""
    value = (value or "").strip()
    if not value or value == current:
        return value
    if value not in program_types(db):
        raise HTTPException(status_code=400, detail="প্রোগ্রামের ধরন তালিকা থেকে বাছুন")
    return value


def _require_programs_edit(db: Session, user: models.User) -> None:
    if not permissions.has_perm(db, user, "guests.programs_edit"):
        raise HTTPException(status_code=403, detail="অতিথির প্রোগ্রাম তালিকা পরিবর্তনের অনুমতি আপনার নেই")


@router.post("/{customer_id}/programs", response_model=schemas.GuestProgramOut)
def add_program_entry(customer_id: str, payload: schemas.ProgramEntryIn, db: Session = Depends(get_db),
                      current_user: models.User = Depends(require_customer_access)):
    """Add a program to the guest's list by hand (an event of the app, or any name).
    Anyone who can open this guest may add / edit / remove hand-added programs —
    a communicator only reaches their own assigned guests (see _get_or_404).
    Programs that came from a registration stay read-only for them."""
    _require_programs_edit(db, current_user)
    customer = _get_or_404(db, customer_id, current_user)
    project = None
    if payload.project_id:
        project = db.get(models.Project, payload.project_id)
        if project is None or not permissions.project_visible(db, current_user, project):
            raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")
    name = " ".join((payload.program_name or "").split()) or (project.name if project else "")
    if not name:
        raise HTTPException(status_code=400, detail="প্রোগ্রামের নাম দিন বা একটি প্রোগ্রাম বাছুন")
    if project is None:
        name = same_program_name(db, current_user, name)
    entry = models.GuestProgramEntry(
        customer_id=customer.id, project_id=project.id if project else None, program_name=name,
        program_type=clean_program_type(db, payload.program_type), fee=payload.fee, session_no=payload.session_no,
        program_date=payload.program_date, note=payload.note.strip(), created_by=current_user.id,
    )
    _apply_attendance(entry, payload.attended, payload.attend_count)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _manual_program(entry)


@router.patch("/{customer_id}/programs/{entry_id}", response_model=schemas.GuestProgramOut)
def update_program_entry(customer_id: str, entry_id: int, payload: schemas.ProgramEntryUpdate, db: Session = Depends(get_db),
                         current_user: models.User = Depends(require_customer_access)):
    data = payload.model_dump(exclude_unset=True)
    # ticking "attended" alone is attendance work, not editing the program list
    only_attendance = set(data) <= {"attended", "attend_count"}
    if not (only_attendance and (permissions.has_perm(db, current_user, "guests.attendance")
                                 or permissions.has_perm(db, current_user, "guests.manage"))):
        _require_programs_edit(db, current_user)
    _get_or_404(db, customer_id, current_user)
    entry = _manual_entry_or_404(db, customer_id, entry_id)
    if "program_name" in data:
        if not (data["program_name"] or "").strip():
            raise HTTPException(status_code=400, detail="প্রোগ্রামের নাম দিন")
        name = " ".join(data["program_name"].split())
        entry.program_name = same_program_name(db, current_user, name) if entry.project_id is None else name
    if "program_type" in data:
        entry.program_type = clean_program_type(db, data["program_type"], entry.program_type or "")
    if "fee" in data:
        entry.fee = data["fee"]
    if "session_no" in data:
        entry.session_no = data["session_no"]
    if "program_date" in data:
        entry.program_date = data["program_date"]
    if "note" in data:
        entry.note = (data["note"] or "").strip()
    if "attended" in data or "attend_count" in data:
        _apply_attendance(entry, data.get("attended", entry.attended), data.get("attend_count"))
    db.commit()
    db.refresh(entry)
    return _manual_program(entry)


@router.delete("/{customer_id}/programs/{entry_id}")
def delete_program_entry(customer_id: str, entry_id: int, db: Session = Depends(get_db),
                         current_user: models.User = Depends(require_customer_access)):
    """Only programs added by hand can be removed; registrations stay."""
    _require_programs_edit(db, current_user)
    _get_or_404(db, customer_id, current_user)
    db.delete(_manual_entry_or_404(db, customer_id, entry_id))
    db.commit()
    return {"ok": True}


def program_key(name: str) -> str:
    """The program a note belongs to = the Programs tab's row: its name, spaces squeezed, lower case."""
    return " ".join((name or "").split()).casefold()[:200]


def _visible_program_notes(db: Session, current_user: models.User, customer_id: str):
    """A guest's live program notes within the group rule: Super Admin all; anyone else the notes they wrote and the
    ones written by members of their own groups (another group's notes stay hidden, like hand-added programs)."""
    q = db.query(models.GuestProgramNote).filter(models.GuestProgramNote.customer_id == customer_id,
                                                 models.GuestProgramNote.deleted_at.is_(None))
    ids = permissions.event_group_ids(db, current_user)
    if ids is None:
        return q
    members = db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id.in_(sorted(ids))) if ids else None
    return q.filter(or_(
        models.GuestProgramNote.created_by == current_user.id,
        models.GuestProgramNote.created_by.in_(members) if members is not None else false(),
    ))


def _may_delete_note(user: models.User, note: models.GuestProgramNote) -> bool:
    return bool(user.is_super_admin) or note.created_by == user.id


def _note_out(note: models.GuestProgramNote, user: models.User) -> schemas.ProgramNoteOut:
    return schemas.ProgramNoteOut(
        id=note.id, program_key=note.program_key, program_name=note.program_name, text=note.text,
        created_at=note.created_at, author=note.creator.name if note.creator else "",
        can_delete=_may_delete_note(user, note),
    )


def _program_notes(db: Session, current_user: models.User, customer_id: str) -> list[schemas.ProgramNoteOut]:
    rows = (_visible_program_notes(db, current_user, customer_id).options(selectinload(models.GuestProgramNote.creator))
            .order_by(models.GuestProgramNote.created_at.desc(), models.GuestProgramNote.id.desc()).all())
    return [_note_out(n, current_user) for n in rows]


@router.post("/{customer_id}/program-notes", response_model=schemas.ProgramNoteOut)
def add_program_note(customer_id: str, payload: schemas.ProgramNoteIn, db: Session = Depends(get_db),
                     current_user: models.User = Depends(require_customer_access)):
    """Add one more note to a program of the guest (Programs tab, "+ নোট") — the same people who may add a date."""
    _require_programs_edit(db, current_user)
    customer, access = _get_for_view(db, customer_id, current_user)
    if access != "full":
        raise HTTPException(status_code=403, detail="এই অতিথির প্রোগ্রামে নোট লেখার অনুমতি আপনার নেই")
    name, text = " ".join(payload.program_name.split()), payload.text.strip()
    if not name or not text:
        raise HTTPException(status_code=400, detail="নোট লিখুন")
    note = models.GuestProgramNote(customer_id=customer.id, program_key=program_key(name), program_name=name[:200],
                                   text=text, created_by=current_user.id)
    db.add(note)
    db.commit()
    db.refresh(note)
    return _note_out(note, current_user)


@router.delete("/{customer_id}/program-notes/{note_id}")
def delete_program_note(customer_id: str, note_id: int, db: Session = Depends(get_db),
                        current_user: models.User = Depends(require_customer_access)):
    """Remove a program note: its writer or a Super Admin. Only marked as removed (kept in the database)."""
    _get_or_404(db, customer_id, current_user)
    note = _visible_program_notes(db, current_user, customer_id).filter(models.GuestProgramNote.id == note_id).first()
    if note is None:
        raise HTTPException(status_code=404, detail="নোট পাওয়া যায়নি")
    if not _may_delete_note(current_user, note):
        raise HTTPException(status_code=403, detail="শুধু যিনি লিখেছেন তিনি (বা সুপার এডমিন) নোট মুছতে পারেন")
    note.deleted_at = datetime.now(models.BD_TZ)
    note.deleted_by = current_user.id
    db.commit()
    return {"ok": True}


@router.put("/{customer_id}/global")
def set_customer_global(customer_id: str, payload: schemas.GlobalSwitchIn, db: Session = Depends(get_db),
                        current_user: models.User = Depends(require_super_admin)):
    """Super Admin: the guest's "সব গ্রুপ (Global)" switch — on = every group sees and works with the guest; off = only
    the guest's own group(s) and the person it is assigned to (other groups' admins: read only)."""
    if db.query(models.Customer.id).filter(models.Customer.id == customer_id).first() is None:
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    permissions.set_customer_global(db, customer_id, payload.is_global)
    db.commit()
    return {"ok": True, "is_global": permissions.is_customer_global(db, customer_id)}


@router.get("/{customer_id}", response_model=schemas.CustomerDetailOut, dependencies=[Depends(require_customer_access)])
def get_customer(customer_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    customer = _get_or_404(db, customer_id, current_user)
    regs_q, tasks_q = _visible_history(db, current_user, customer_id)
    regs = regs_q.order_by(models.Registration.created_at.desc()).all()
    from .tasks import _history_entry

    # every registration's task history in ONE query (was one query per registration)
    history: dict[int, list] = {}
    reg_ids = [r.id for r in regs]
    if reg_ids:
        for row in tasks_q.filter(models.Task.registration_id.in_(reg_ids)).order_by(models.Task.created_at.asc()).all():
            history.setdefault(row.registration_id, []).append(_history_entry(row))

    last_assigned_comm_name, last_assigned_at = _get_last_assignment_summary(db, customer_id)
    base = _to_out(db, customer, last_assigned_comm_name=last_assigned_comm_name, last_assigned_at=last_assigned_at)
    standalone_tasks = tasks_q.filter(
        models.Task.customer_id == customer_id,
        models.Task.registration_id.is_(None),
    ).order_by(models.Task.created_at.desc()).all()
    return schemas.CustomerDetailOut(
        **base.model_dump(),
        registrations=[
            schemas.CustomerRegistrationSummary(
                registration_id=cast(int, r.id),
                reg_id=cast(str, r.reg_id),
                project_id=cast(str, r.project_id),
                project_name=r.project.name if r.project else "",
                data=cast(dict[str, Any], r.data or {}),
                field_labels={
                    field.key: field.label
                    for field in (r.project.form_fields if r.project else [])
                },
                created_at=cast(datetime, r.created_at),
                task_history=history.get(r.id, []),
            )
            for r in regs
        ],
        lead_history=[_history_entry(row) for row in standalone_tasks],
    )


@router.patch("/{customer_id}", response_model=schemas.CustomerOut, dependencies=[Depends(require_customer_profile_edit)])
def update_customer(customer_id: str, payload: schemas.CustomerUpdate, db: Session = Depends(get_db),
                    current_user: models.User = Depends(get_current_user)):
    customer = _get_or_404(db, customer_id, current_user)
    data = payload.model_dump(exclude_unset=True)
    want_merge = bool(data.pop("merge", False))
    from .. import guest_contacts, guest_merge

    # A number / e-mail typed here that another guest profile has: the same
    # person was entered twice. Without `merge` the page is told who it is
    # (it asks "একসাথে করবেন?"); with `merge` that profile is merged into this one.
    owners: dict[str, models.Customer] = {}
    for kind, field in (("phone", "mobile"), ("email", "email")):
        for value in guest_contacts.split_values(data.get(field) or ""):
            owner = guest_contacts.owner_of(db, kind, value)
            if owner is not None and owner.id != customer.id:
                owners[owner.id] = owner
    if owners and not want_merge:
        found = list(owners.values())
        raise HTTPException(status_code=409, detail={
            "code": "merge_needed",
            "message": "এই নম্বর / ইমেইল অন্য প্রোফাইলে আছে — একই ব্যক্তি হলে দুটি প্রোফাইল একসাথে (মার্জ) করা যাবে",
            "profiles": [
                {"customer_id": o.id, "visible": permissions.customer_visible(db, current_user, o.id),
                 "full_name": o.full_name if permissions.customer_visible(db, current_user, o.id) else "",
                 "mobile": o.mobile if permissions.customer_visible(db, current_user, o.id) else ""}
                for o in found
            ],
        })
    for owner in owners.values():
        if not permissions.customer_visible(db, current_user, owner.id):
            raise HTTPException(status_code=403, detail="অন্য গ্রুপের অতিথির প্রোফাইল মার্জ করার অনুমতি নেই")
        guest_merge.merge(db, customer, owner, current_user)
    if owners:
        db.refresh(customer)

    # মোবাইল / ইমেইল may hold several values separated by commas
    # ("01711…, 01811…"): the first is the main one, the rest are kept as the
    # guest's extra numbers / e-mails (one guest per number — no duplicates).
    if "mobile" in data:
        phones = guest_contacts.split_values(data.pop("mobile") or "")
        if not phones:
            raise HTTPException(status_code=400, detail="মোবাইল নম্বর আবশ্যক")
        current_phones, _ = guest_contacts.all_values(db, customer)
        if owners:  # the merged profile's other numbers stay too
            typed = {contact_keys.phone_key(p) for p in phones}
            phones += [p for p in current_phones if contact_keys.phone_key(p) not in typed]
        if [contact_keys.phone_key(p) for p in phones] != [contact_keys.phone_key(p) for p in current_phones]:
            guest_contacts.set_all(db, customer, "phone", phones, current_user.id)
    if "email" in data:
        emails = guest_contacts.split_values(data.pop("email") or "")
        _, current_emails = guest_contacts.all_values(db, customer)
        if owners:
            typed = {e.lower() for e in emails}
            emails += [e for e in current_emails if e.lower() not in typed]
        if [e.lower() for e in emails] != [e.lower() for e in current_emails]:
            guest_contacts.set_all(db, customer, "email", emails, current_user.id)
    if "extra_data" in data and data["extra_data"] is not None:
        # custom guest fields of type tel / email: a changed value must be a valid number / address
        typed = {f.key: f.type for f in db.query(models.CustomerField.key, models.CustomerField.type)
                 .filter(models.CustomerField.type.in_(("tel", "email")))}
        for key, value in data["extra_data"].items():
            if key in typed and isinstance(value, str) and value != (customer.extra_data or {}).get(key):
                error = contact_keys.contact_error(**{"phone" if typed[key] == "tel" else "email": value})
                if error:
                    raise HTTPException(status_code=400, detail=error)
        merged = dict(customer.extra_data or {})
        for key, value in data["extra_data"].items():
            label = str(key).strip()[:120]
            if not label:
                continue
            if value is None:  # null removes a field added by hand
                merged.pop(label, None)
            else:
                merged[label] = value if not isinstance(value, str) else value[:2000]
        customer.extra_data = merged
        data.pop("extra_data")
    for field, value in data.items():
        setattr(customer, field, value)
    db.commit()
    db.refresh(customer)
    return _to_out(db, customer)


@router.post("/{customer_id}/merge", response_model=schemas.CustomerOut, dependencies=[Depends(require_customer_edit_access)])
def merge_customer(customer_id: str, payload: schemas.CustomerMergeIn, db: Session = Depends(get_db),
                   current_user: models.User = Depends(get_current_user)):
    """Merge another profile of the same person into this one (the other one
    is removed; everything it had moves here)."""
    from .. import guest_merge

    target = _get_or_404(db, customer_id, current_user)
    other = _get_or_404(db, payload.other_id, current_user)
    guest_merge.merge(db, target, other, current_user)
    db.commit()
    db.refresh(target)
    return _to_out(db, target)


@router.get("/{customer_id}/family", dependencies=[Depends(require_customer_access)])
def list_customer_family(customer_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The guest's linked family profiles with the relation of each."""
    from .. import guest_family

    return guest_family.family_of(db, _get_for_view(db, customer_id, current_user)[0], current_user)  # read: view access is enough


@router.post("/{customer_id}/family", dependencies=[Depends(require_customer_profile_edit)])
def add_customer_family(customer_id: str, payload: schemas.CustomerFamilyIn, db: Session = Depends(get_db),
                        current_user: models.User = Depends(get_current_user)):
    """Link another guest profile as a family member (saved on both profiles)."""
    from .. import guest_family

    customer = _get_or_404(db, customer_id, current_user)
    other = _get_or_404(db, payload.related_id, current_user)
    try:
        guest_family.link(db, customer.id, other.id, payload.relation, payload.reverse_relation, current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return guest_family.family_of(db, customer, current_user)


@router.delete("/{customer_id}/family/{related_id}", dependencies=[Depends(require_customer_profile_edit)])
def remove_customer_family(customer_id: str, related_id: str, db: Session = Depends(get_db),
                           current_user: models.User = Depends(get_current_user)):
    """Remove a family link (from both profiles)."""
    from .. import guest_family

    customer = _get_or_404(db, customer_id, current_user)
    guest_family.unlink(db, customer.id, related_id)
    db.commit()
    return guest_family.family_of(db, customer, current_user)


@router.get("/{customer_id}/contacts", dependencies=[Depends(require_customer_access)])
def list_customer_contacts(customer_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """All phone numbers / e-mails of the guest (main one first)."""
    from .. import guest_contacts

    return guest_contacts.contacts_of(_get_for_view(db, customer_id, current_user)[0], db)  # read: view access is enough


@router.post("/{customer_id}/contacts", dependencies=[Depends(require_customer_profile_edit)])
def add_customer_contact(customer_id: str, payload: schemas.CustomerContactIn, db: Session = Depends(get_db),
                         current_user: models.User = Depends(get_current_user)):
    """Add another phone / e-mail. One that another guest already has is
    refused (409) — the same person must not get two profiles."""
    from .. import guest_contacts

    customer = _get_or_404(db, customer_id, current_user)
    if payload.kind not in ("phone", "email"):
        raise HTTPException(status_code=400, detail="kind হবে phone অথবা email")
    if not guest_contacts.add_contact(db, customer, payload.kind, payload.value, current_user.id):
        raise HTTPException(status_code=400, detail="এটি আগে থেকেই এই প্রোফাইলে আছে")
    db.commit()
    return guest_contacts.contacts_of(customer, db)


@router.post("/{customer_id}/contacts/remove", dependencies=[Depends(require_customer_profile_edit)])
def remove_customer_contact(customer_id: str, payload: schemas.CustomerContactIn, db: Session = Depends(get_db),
                            current_user: models.User = Depends(get_current_user)):
    """Remove a phone / e-mail — at least one phone number always stays."""
    from .. import guest_contacts

    customer = _get_or_404(db, customer_id, current_user)
    guest_contacts.remove_contact(db, customer, payload.kind, payload.value)
    db.commit()
    return guest_contacts.contacts_of(customer, db)


@router.post("/{customer_id}/contacts/primary", dependencies=[Depends(require_customer_profile_edit)])
def make_customer_contact_primary(customer_id: str, payload: schemas.CustomerContactIn, db: Session = Depends(get_db),
                                  current_user: models.User = Depends(get_current_user)):
    """Make an extra phone / e-mail the main one (the old main becomes extra)."""
    from .. import guest_contacts

    customer = _get_or_404(db, customer_id, current_user)
    guest_contacts.make_primary(db, customer, payload.kind, payload.value)
    db.commit()
    return guest_contacts.contacts_of(customer, db)


@router.post("/{customer_id}/profile-image", response_model=schemas.CustomerOut)
async def upload_customer_profile_image(
    customer_id: str,
    file: UploadFile = File(...),
    original: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    _current_user: models.User = Depends(require_customer_profile_edit),
):
    customer = _get_or_404(db, customer_id, _current_user)
    prefix = f"customer_{customer.id}"
    url, original_url = await save_image_pair(file, original, prefix, settings.upload_dir)
    old = [customer.profile_image_url, customer.profile_image_original_url]
    customer.profile_image_url = url
    customer.profile_image_original_url = original_url
    db.commit()
    db.refresh(customer)
    keep = {os.path.join(settings.upload_dir, os.path.basename(x)) for x in (url, original_url) if x}
    for item in old:
        remove_old_upload(settings.upload_dir, item, prefix + "_", keep)
    return _to_out(db, customer)


@router.get("/{customer_id}/followups", response_model=list[schemas.CustomerFollowUpOut], dependencies=[Depends(require_customer_access)])
def list_customer_followups(customer_id: str, db: Session = Depends(get_db),
                            current_user: models.User = Depends(get_current_user)):
    _get_or_404(db, customer_id, current_user)
    rows = db.query(models.CustomerFollowUp).filter(
        models.CustomerFollowUp.customer_id == customer_id
    ).order_by(models.CustomerFollowUp.scheduled_at.desc()).all()
    return [_followup_out(row) for row in rows]


@router.post("/{customer_id}/followups", response_model=schemas.CustomerFollowUpOut)
def create_customer_followup(
    customer_id: str,
    payload: schemas.CustomerFollowUpCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_customer_profile_edit),
):
    customer = _get_or_404(db, customer_id, current_user)
    if not stages.is_valid(db, payload.stage):
        raise HTTPException(status_code=400, detail="সঠিক স্টেজ নির্বাচন করুন")
    # whoever may assign tasks (admin role / "tasks.assign") picks the communicator;
    # a plain communicator's follow-ups are always their own
    assigns_others = permissions.sees_all_tasks(db, current_user)
    assigned_to = current_user.id if current_user.role == "executive" and not assigns_others else payload.assigned_to
    assignee = _validate_followup_assignee(db, assigned_to)
    if assigns_others and assignee is None:
        raise HTTPException(status_code=400, detail="একজন বাণীবাহক নির্বাচন করুন")

    item = models.CustomerFollowUp(
        customer_id=customer.id,
        assigned_to=assigned_to,
        created_by=current_user.id,
        scheduled_at=payload.scheduled_at,
        note=payload.note.strip(),
        result=payload.result.strip(),
        stage=payload.stage,
    )
    db.add(item)
    db.flush()

    from .tasks import _task_group_id, _validate_assignment_capacity
    _validate_assignment_capacity(db, assigned_to)
    group_id = permissions.actor_group_id(db, current_user)
    if not permissions.has_perm(db, current_user, "guests.manage"):
        # allowed only as the guest's communicator: it stays in the group of the work they were given, else the guest's
        # own group would not see it and the communicator's group would
        own = (db.query(models.Task).filter(models.Task.customer_id == customer.id, models.Task.assigned_to == current_user.id)
               .order_by(models.Task.created_at.desc(), models.Task.id.desc()).first())
        group_id = _task_group_id(db, own) if own else group_id
    task = models.Task(
        group_id=group_id,
        title=f"Follow-up — {customer.full_name or 'Client'}",
        description=payload.note.strip() or "Scheduled customer follow-up",
        assigned_to=assigned_to,
        assigned_at=datetime.now(models.BD_TZ),
        created_by=current_user.id,
        customer_id=customer.id,
        followup_id=item.id,
        due_date=payload.scheduled_at,
        stage=payload.stage,
        status="pending",
    )
    db.add(task)
    db.flush()
    task.root_task_id = task.id
    customer.followup_active = True
    customer.next_following_date = payload.scheduled_at
    notify(db, assigned_to, f'ফলোআপ নির্ধারিত হয়েছে: "{customer.full_name}"', "task_assigned", f"/admin/customers/{customer.id}")
    db.commit()
    db.refresh(item)
    return _followup_out(item)


@router.patch("/{customer_id}/followups/{followup_id}", response_model=schemas.CustomerFollowUpOut)
def update_customer_followup(
    customer_id: str,
    followup_id: int,
    payload: schemas.CustomerFollowUpUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_customer_edit_access),
):
    customer = _get_or_404(db, customer_id, current_user)
    item = db.query(models.CustomerFollowUp).filter(
        models.CustomerFollowUp.id == followup_id,
        models.CustomerFollowUp.customer_id == customer_id,
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="ফলোআপ পাওয়া যায়নি")
    assigns_others = permissions.sees_all_tasks(db, current_user)
    if not assigns_others and item.assigned_to != current_user.id:
        raise HTTPException(status_code=403, detail="এই ফলোআপ পরিবর্তনের অনুমতি নেই")
    data = payload.model_dump(exclude_unset=True)
    if data.get("stage") and not stages.is_valid(db, data["stage"]):
        raise HTTPException(status_code=400, detail="সঠিক স্টেজ নির্বাচন করুন")
    if "assigned_to" in data:
        if not assigns_others:
            data.pop("assigned_to")
        else:
            if not data["assigned_to"]:
                raise HTTPException(status_code=400, detail="একজন বাণীবাহক নির্বাচন করুন")
            _validate_followup_assignee(db, data["assigned_to"])
    if data.get("completed") is True and not item.completed and not assigns_others:
        from .tasks import _validate_followup_capacity
        _validate_followup_capacity(db, current_user)
    if data.get("completed") is True and not item.completed:
        item.completed_at = datetime.now(models.BD_TZ)
    elif data.get("completed") is False:
        item.completed_at = None
    for key, value in data.items():
        setattr(item, key, value.strip() if isinstance(value, str) else value)

    task = db.query(models.Task).filter(models.Task.followup_id == item.id).first()
    if task:
        if task.assigned_to != item.assigned_to:
            from .tasks import _validate_assignment_capacity
            _validate_assignment_capacity(db, item.assigned_to)
            task.assigned_at = datetime.now(models.BD_TZ)
            task.is_next_followup = False
        task.due_date = item.scheduled_at
        task.assigned_to = item.assigned_to
        task.stage = item.stage
        task.executive_remarks = item.result
        if item.completed and task.status != "completed":
            task.completed_by = current_user.id
        task.status = "completed" if item.completed else "pending"
        task.completed_at = item.completed_at
        if item.completed:
            # stays with the task's own group (no longer shared with every group)
            from .tasks import _task_group_id
            permissions.link_customer(db, customer.id, _task_group_id(db, task))
    db.commit()
    db.refresh(item)
    return _followup_out(item)


@router.post("/{customer_id}/leads/merge")
def merge_guest_leads(customer_id: str, payload: schemas.LeadMergeIn, db: Session = Depends(get_db),
                      current_user: models.User = Depends(require_customer_edit_access)):
    """All Leads: one lead dragged onto another. The source lead's data goes into the target (same data once,
    unique data added); the source leaves All Leads and its open tasks leave the task list."""
    _get_or_404(db, customer_id, current_user)
    regs_q, tasks_q = _visible_history(db, current_user, customer_id)
    visible = {f"reg-{rid}" for (rid,) in regs_q.with_entities(models.Registration.id).all()}
    visible |= {f"task-{tid}" for (tid,) in tasks_q.filter(models.Task.customer_id == customer_id)
                .with_entities(models.Task.id).all()}
    if payload.source not in visible or payload.target not in visible:
        raise HTTPException(status_code=404, detail="লিড পাওয়া যায়নি")
    result = lead_tools.merge_leads(db, current_user, customer_id, payload.source, payload.target)
    db.commit()
    return result


@router.delete("/{customer_id}", dependencies=[Depends(require_admin_or_perm("guests.delete"))])
def delete_customer(customer_id: str, db: Session = Depends(get_db),
                    current_user: models.User = Depends(get_current_user)):
    customer = _get_or_404(db, customer_id, current_user)
    ids = permissions.event_group_ids(db, current_user)
    if ids is not None and not permissions.is_legacy_admin(current_user):
        # only the groups whose role / extra gives "guests.delete" (never the union of every group's role:
        # an admin of group A who is a plain member of group B cannot delete B's guests)
        ids = set(permissions.managed_group_ids(db, current_user, "guests.delete") or set()) | {
            g.group_id for g in permissions.active_grants(db, current_user.id) if g.group_id}
        mine = db.query(models.CustomerGroup.group_id).filter(
            models.CustomerGroup.customer_id == customer_id,
            models.CustomerGroup.group_id.in_(sorted(ids)) if ids else false(),
        ).first()
        if mine is None:
            raise HTTPException(status_code=403, detail="এই অতিথির প্রোফাইল মোছার অনুমতি আপনার নেই")
    if ids is not None:
        others = db.query(models.CustomerGroup.group_id).filter(
            models.CustomerGroup.customer_id == customer_id,
            models.CustomerGroup.group_id.not_in(sorted(ids)),
        ).first()
        if others is not None:
            # also used by another group (or shared): remove it only from mine
            db.query(models.CustomerGroup).filter(
                models.CustomerGroup.customer_id == customer_id, models.CustomerGroup.group_id.in_(sorted(ids))
            ).delete(synchronize_session=False)
            db.commit()
            return {"ok": True, "unlinked": True}
    db.delete(customer)
    db.commit()
    return {"ok": True}


# ── Global schema for the extra personal-data fields (admin only) ──


@fields_router.get("", response_model=list[schemas.CustomerFieldOut], dependencies=[Depends(require_customer_access)])
def list_customer_fields(db: Session = Depends(get_db)):
    return db.query(models.CustomerField).order_by(models.CustomerField.position).all()


# a new custom field on every guest profile = "Create / edit guest profiles"
@fields_router.put("", response_model=list[schemas.CustomerFieldOut], dependencies=[Depends(require_admin_or_perm("guests.manage"))])
def replace_customer_fields(fields: list[schemas.CustomerFieldIn], db: Session = Depends(get_db)):
    keys = [f.key for f in fields]
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=400, detail="একই ফিল্ড key দুইবার দেওয়া যাবে না")

    db.query(models.CustomerField).delete()
    for i, f in enumerate(fields):
        db.add(models.CustomerField(key=f.key, label=f.label, type=f.type, options=f.options, position=i))
    db.commit()
    return db.query(models.CustomerField).order_by(models.CustomerField.position).all()
