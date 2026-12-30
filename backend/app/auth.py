from datetime import datetime, timedelta, timezone
import hashlib
import re
from zoneinfo import ZoneInfo
# dhaka_time = expire.astimezone(ZoneInfo("Asia/Dhaka"))
import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import models
from .config import settings
from .database import get_db

bearer_scheme = HTTPBearer(auto_error=False)

# Meta's App Review logs in with this account. The reviewer is an outsider: they open only the test conversation
# assigned to the account (social_access.only_assigned) and nothing else of the app.
REVIEWER_USERNAME = "meta.reviewer"
_REVIEWER_PATHS = re.compile(
    r"GET /api/(auth/me|nav/badges|social/(accounts|contacts|counts|unread-count|labels|entry-limits|lead-requirements"
    r"|contacts/\d+/(messages|info|assignment)))"
    r"|POST /api/(auth/logout|social/contacts/\d+/(messages|read|typing))")


def is_reviewer(user: models.User) -> bool:
    return (user.username or "").lower() == REVIEWER_USERNAME


def validate_new_password(password: str) -> None:
    if len(password) < settings.password_min_length:
        raise HTTPException(
            status_code=400,
            detail=f"পাসওয়ার্ড কমপক্ষে {settings.password_min_length} অক্ষরের হতে হবে।",
        )
    if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        raise HTTPException(status_code=400, detail="পাসওয়ার্ডে অন্তত একটি অক্ষর এবং একটি সংখ্যা থাকতে হবে।")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: str, role: str, password_hash: str | None = None) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    import uuid as _uuid
    # jti: lets Logout end exactly this login (see RevokedToken)
    payload = {"sub": user_id, "role": role, "typ": "access", "exp": expire, "jti": _uuid.uuid4().hex}
    if password_hash:
        # changing / resetting the password ends every older session
        payload["pwd"] = password_fingerprint(password_hash)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_password_reset_token(user: models.User) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=30)
    fingerprint = hashlib.sha256(user.password_hash.encode("utf-8")).hexdigest()[:20]
    payload = {"sub": user.id, "purpose": "password_reset", "pwd": fingerprint, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_password_reset_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=400, detail="রিসেট লিংকটি সঠিক নয় অথবা মেয়াদ শেষ।") from exc
    if payload.get("purpose") != "password_reset":
        raise HTTPException(status_code=400, detail="রিসেট লিংকটি সঠিক নয়।")
    return payload


def password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:20]


def _decode_token(credentials: HTTPAuthorizationCredentials | None) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="লগইন করা নেই — অনুগ্রহ করে লগইন করুন")
    try:
        return jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="সেশনের মেয়াদ শেষ, আবার লগইন করুন")


def get_user_from_token(token: str, db: Session) -> models.User:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="টোকেন সঠিক নয় অথবা মেয়াদ শেষ") from exc
    # a password-reset (or any other purpose) token is never a login session
    if payload.get("purpose") or payload.get("typ", "access") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="টোকেন সঠিক নয়")
    if payload.get("jti") and db.get(models.RevokedToken, payload["jti"]) is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="লগআউট করা হয়েছে, আবার লগইন করুন")
    user = db.query(models.User).filter(models.User.id == payload.get("sub")).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="অ্যাকাউন্ট পাওয়া যায়নি অথবা নিষ্ক্রিয় করা হয়েছে")
    if payload.get("pwd") and payload["pwd"] != password_fingerprint(user.password_hash or ""):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="পাসওয়ার্ড বদলানো হয়েছে, আবার লগইন করুন")
    # who is acting in this request — a notification made now names them as the sender
    db.info["qf_actor_id"] = user.id
    return user


def revoke_token(token: str, db: Session) -> None:
    """End one login now (Logout). Kept until the token would expire anyway."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return
    jti = payload.get("jti")
    if not jti or db.get(models.RevokedToken, jti) is not None:
        return
    expires = datetime.fromtimestamp(int(payload.get("exp", 0)), tz=timezone.utc).astimezone(models.BD_TZ).replace(tzinfo=None)
    db.add(models.RevokedToken(jti=jti, expires_at=expires))


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    payload = _decode_token(credentials)
    user = get_user_from_token(credentials.credentials, db)
    if is_reviewer(user) and not _REVIEWER_PATHS.fullmatch(f"{request.method} {request.url.path.rstrip('/')}"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই অ্যাকাউন্ট শুধু পরীক্ষার কথোপকথন দেখতে পারে")
    from . import activity_journal  # deferred: it imports models only

    activity_journal.set_actor(db, user)
    from . import ai_usage

    ai_usage.set_user(user.id)  # AI model usage is counted for this person (ai_usage.py)  # দৈনিক পরিবর্তন: this request's changes are this person's
    return user


def require_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    # a Super Admin is always allowed, whatever legacy role string they carry
    if current_user.role != "admin" and not current_user.is_super_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এর জন্য এডমিন অনুমতি প্রয়োজন")
    return current_user


def require_customer_access(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
) -> models.User:
    """Customer profiles span every program. Access is decided solely by the
    Roles & Permissions system now (see `permissions.py`) — no per-user flag."""
    from . import permissions  # deferred: permissions.py imports this module

    if permissions.has_perm(db, current_user, "guests.view"):
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="অতিথির তালিকা দেখার অনুমতি আপনার নেই")


def require_customer_edit_access(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
) -> models.User:
    from . import permissions

    if permissions.has_perm(db, current_user, "guests.manage"):
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="অতিথির প্রোফাইল পরিবর্তনের অনুমতি আপনার নেই")


def require_customer_profile_edit(
    customer_id: str, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
) -> models.User:
    """Editing one guest's profile: "guests.manage", or the communicator the guest is assigned to."""
    from . import permissions

    if permissions.has_perm(db, current_user, "guests.manage") or permissions.is_customer_assignee(db, current_user, customer_id):
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="অতিথির প্রোফাইল পরিবর্তনের অনুমতি আপনার নেই")


def require_customer_attendance_access(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
) -> models.User:
    from . import permissions

    if permissions.has_perm(db, current_user, "guests.attendance") or permissions.has_perm(db, current_user, "guests.manage"):
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="উপস্থিতি পরিবর্তনের অনুমতি আপনার নেই")


def require_event_create_access(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
) -> models.User:
    from . import permissions

    if permissions.has_perm(db, current_user, "events.create"):
        return current_user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="প্রোগ্রাম তৈরি করার অনুমতি নেই")


# Per-project ProjectPermission rows are retired: every one of these features
# now maps to a single global permission key from the Roles & Permissions
# catalog, so a role's access is identical across every project/event.
PERMISSION_FEATURES = {
    "can_view",
    "can_view_registrations",
    "can_edit_event",
    "can_edit_fields",
    "can_publish",
    "can_export",
    "can_manage_tasks",
}

_FEATURE_TO_PERMISSION = {
    "can_view": "events.view",
    "can_view_registrations": "events.registrations",
    "can_edit_event": "events.edit",
    "can_edit_fields": "events.edit",
    "can_publish": "events.publish",
    "can_export": "events.view",
    "can_manage_tasks": "tasks.view",
}


# changing an event is decided by the role held in THAT event's group
_WRITE_PERMISSIONS = {"events.edit", "events.publish"}


def require_permission(feature: str):
    """Dependency factory. Super Admin always passes; everyone else needs the
    matching global permission from their role (Roles & Permissions page).
    `project_id` is still accepted as a path param for route-shape compatibility
    but no longer changes the outcome — access is the same for every project."""
    assert feature in PERMISSION_FEATURES, f"Unknown permission feature: {feature}"
    permission_key = _FEATURE_TO_PERMISSION[feature]

    def dependency(
        project_id: str,
        current_user: models.User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> models.User:
        from . import permissions

        project = db.query(models.Project).filter(models.Project.id == project_id).first()
        # the role's permission, or one given to this person for this program only
        granted_here = permission_key in permissions.project_extra_permissions(db, current_user, project_id)
        if not granted_here and not permissions.has_perm(db, current_user, permission_key):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই কাজের অনুমতি আপনার নেই")
        if project is not None and not permissions.project_visible(db, current_user, project):
            # another group's event: behave as if it did not exist
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="প্রোগ্রাম পাওয়া যায়নি")
        if project is not None and permission_key in _WRITE_PERMISSIONS and not permissions.can_change_event(
            db, current_user, project, permission_key
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই প্রোগ্রাম পরিবর্তনের অনুমতি আপনার নেই")
        return current_user

    return dependency
