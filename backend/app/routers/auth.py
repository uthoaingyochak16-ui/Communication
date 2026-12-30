from typing import Optional
from datetime import datetime
import os
import uuid
import re

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import account_archive, contact_keys, models, schemas
from fastapi.security import HTTPAuthorizationCredentials

from ..auth import (
    bearer_scheme, revoke_token,
    create_access_token, create_password_reset_token, decode_password_reset_token,
    get_current_user, hash_password, password_fingerprint, validate_new_password, verify_password,
)
from ..database import get_db
from ..config import settings
from ..image_utils import remove_old_upload, save_image_pair, validate_image_upload
from ..permissions import build_user_out, seed_roles
from ..rate_limit import rate_limiter
from .notifications import notify
from ..models import bd_now

router = APIRouter(prefix="/api/auth", tags=["auth"])

_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password-1")


@router.post("/forgot-password")
def forgot_password(payload: schemas.ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(
        request, scope="forgot-password", limit=settings.reset_rate_limit,
        window_seconds=settings.reset_rate_window_seconds,
    )
    email = payload.email.lower().strip()
    user = db.query(models.User).filter(models.User.email == email, models.User.is_active.is_(True)).first()
    if user:
        from .public import _send_email_detailed
        token = create_password_reset_token(user)
        from .. import site_url
        reset_url = f"{site_url.reset_base()}/reset-password?token={token}"
        _send_email_detailed(
            user.email,
            "Quantum CRM — পাসওয়ার্ড রিসেট",
            f"""
            <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:28px;color:#344054">
              <h2 style="color:#2554C7">পাসওয়ার্ড রিসেট করুন</h2>
              <p>আপনার Quantum CRM অ্যাকাউন্টের নতুন পাসওয়ার্ড সেট করতে নিচের বাটনে ক্লিক করুন।</p>
              <p style="margin:28px 0"><a href="{reset_url}" style="background:#2554C7;color:white;padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:bold">নতুন পাসওয়ার্ড সেট করুন</a></p>
              <p style="font-size:12px;color:#667085">এই লিংক ৩০ মিনিট পর্যন্ত কার্যকর থাকবে। আপনি এই অনুরোধ না করে থাকলে ইমেইলটি উপেক্ষা করুন।</p>
            </div>
            """,
        )
    return {"message": "এই ইমেইলে অ্যাকাউন্ট থাকলে পাসওয়ার্ড রিসেট লিংক পাঠানো হয়েছে।"}


@router.post("/reset-password")
def reset_password(payload: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    validate_new_password(payload.new_password)
    token_data = decode_password_reset_token(payload.token)
    user = db.query(models.User).filter(models.User.id == token_data.get("sub"), models.User.is_active.is_(True)).first()
    if not user or token_data.get("pwd") != password_fingerprint(user.password_hash):
        raise HTTPException(status_code=400, detail="রিসেট লিংকটি সঠিক নয় অথবা ইতিমধ্যে ব্যবহার করা হয়েছে।")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "পাসওয়ার্ড সফলভাবে পরিবর্তন হয়েছে। এখন লগইন করুন।"}


@router.post("/register", response_model=schemas.TokenResponse)
def register(payload: schemas.RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Public self-signup. The account starts as a New User with only the four
    starter sections; a group admin unlocks more by adding it to a group."""
    rate_limiter.check(
        request, scope="register", limit=settings.register_rate_limit,
        window_seconds=settings.register_rate_window_seconds,
    )
    name = payload.name.strip()
    username = payload.username.lower().strip()
    email = payload.email.lower().strip()
    phone = payload.phone.strip()
    if not name:
        raise HTTPException(status_code=400, detail="পূর্ণ নাম লিখুন")
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="সঠিক ইমেইল ঠিকানা লিখুন")
    if error := contact_keys.contact_error(phone=phone, email=email):
        raise HTTPException(status_code=400, detail=error)
    if not phone:
        raise HTTPException(status_code=400, detail="মোবাইল নম্বর আবশ্যক")
    if not re.fullmatch(r"[a-z0-9._-]+", username):
        raise HTTPException(status_code=400, detail="ইউজারনেমে শুধু ইংরেজি অক্ষর (a-z), সংখ্যা (0-9), ডট (.), আন্ডারস্কোর (_) ও হাইফেন (-) ব্যবহার করুন। স্পেস বা বাংলা অক্ষর নয়। উদাহরণ: rahim_ahmed, rahim.ahmed, rahim-123")
    validate_new_password(payload.password)
    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=400, detail="এই ইমেইল দিয়ে ইতিমধ্যে অ্যাকাউন্ট আছে")
    if db.query(models.User).filter(models.User.username == username).first():
        raise HTTPException(status_code=400, detail="এই ইউজারনেম ইতিমধ্যে ব্যবহৃত হচ্ছে")

    seed_roles(db)
    admins = db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True)).all()
    # same phone / email as a deleted account: nothing here proves it is the same person, so only an admin brings that
    # account (its data and group roles) back — ইউজার → নতুন ইউজার with the same phone / email (users.create_user)
    if account_archive.find_archived(db, phone, email) is not None:
        for admin in admins:
            notify(db, admin.id, f"মুছে ফেলা অ্যাকাউন্টের ফোন / ইমেইল দিয়ে সাইনআপের চেষ্টা: {name}, {phone} — সঠিক ব্যক্তি হলে "
                                 "ইউজার পেজ থেকে একই ফোন / ইমেইলে ইউজার যোগ করুন, আগের ডেটা ও রোল ফিরবে",
                   "new_account", "/admin/users")
        db.commit()
        raise HTTPException(status_code=403, detail="এই ফোন বা ইমেইলে আগে একটি অ্যাকাউন্ট ছিল। আবার চালু করতে এডমিনের সাথে যোগাযোগ করুন।")
    user = models.User(
        name=name,
        username=username,
        email=email,
        phone=phone,
        designation=payload.designation.strip(),
        center=payload.center.strip(),
        password_hash=hash_password(payload.password),
        role="new_user",
    )
    db.add(user)
    db.flush()
    account_archive.log(db, user.id, "created", None, {"via": "signup"})
    message = f"নতুন অ্যাকাউন্ট খোলা হয়েছে: {name}"
    for admin in admins:
        notify(db, admin.id, message, "new_account", f"/admin/users/{user.id}")
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.role, user.password_hash)
    return schemas.TokenResponse(access_token=token, user=build_user_out(db, user))


@router.post("/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(
        request, scope="login", limit=settings.login_rate_limit,
        window_seconds=settings.login_rate_window_seconds, record=False,
    )
    login_id = (payload.username or payload.email or "").lower().strip()
    user = db.query(models.User).filter(
        or_(models.User.username == login_id, models.User.email == login_id),
    ).first()
    account_scope = f"login-account:{login_id}"
    # per-account limit too, so rotating IPs cannot guess one person's password
    rate_limiter.check_key(account_scope, limit=settings.login_account_limit,
                           window_seconds=settings.login_rate_window_seconds, record=False)
    # bcrypt runs even for an unknown account, so timing does not reveal who exists
    ok = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not ok:
        rate_limiter.check_key(account_scope, limit=settings.login_account_limit,
                               window_seconds=settings.login_rate_window_seconds)
        rate_limiter.check(
            request, scope="login", limit=settings.login_rate_limit,
            window_seconds=settings.login_rate_window_seconds,
        )
        raise HTTPException(status_code=401, detail="ইমেইল/ইউজারনেম অথবা পাসওয়ার্ড ভুল")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="এই অ্যাকাউন্টটি নিষ্ক্রিয় করা হয়েছে")

    if user.role == "executive":
        now = bd_now()
        open_sessions = (
            db.query(models.ExecutiveSession)
            .filter(
                models.ExecutiveSession.user_id == user.id,
                models.ExecutiveSession.logout_at.is_(None),
            )
            .all()
        )
        for session in open_sessions:
            session.logout_at = session.last_heartbeat_at or now
        db.add(
            models.ExecutiveSession(
                user_id=user.id,
                login_at=now,
                last_heartbeat_at=now,
            )
        )
        db.commit()

    token = create_access_token(user.id, user.role, user.password_hash)
    rate_limiter.reset(request, scope="login")
    rate_limiter.reset_key(account_scope)
    return schemas.TokenResponse(access_token=token, user=build_user_out(db, user))


@router.get("/me", response_model=schemas.UserOut)
def me(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_user_out(db, current_user)


@router.patch("/profile", response_model=schemas.UserOut)
def update_own_profile(
    payload: schemas.OwnProfileUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name = payload.name.strip()
    email = payload.email.lower().strip()
    if not name:
        raise HTTPException(status_code=400, detail="পূর্ণ নাম লিখুন")
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="সঠিক ইমেইল ঠিকানা লিখুন")
    phone = payload.phone.strip()
    if not phone:
        raise HTTPException(status_code=400, detail="মোবাইল নম্বর আবশ্যক")
    # only a changed value is checked: an older number in another format does not block the rest of the profile
    if error := contact_keys.contact_error(
        phone=phone if phone != (current_user.phone or "") else None,
        email=email if email != (current_user.email or "").lower() else None,
    ):
        raise HTTPException(status_code=400, detail=error)
    duplicate = (
        db.query(models.User)
        .filter(models.User.email == email, models.User.id != current_user.id)
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="এই ইমেইল দিয়ে অন্য একটি অ্যাকাউন্ট আছে")

    current_user.name = name
    current_user.email = email
    current_user.phone = phone
    current_user.designation = payload.designation.strip()
    current_user.center = payload.center.strip()
    if payload.age is not None and not (0 < payload.age < 130):
        raise HTTPException(status_code=400, detail="সঠিক বয়স দিন")
    current_user.age = payload.age
    current_user.gender = payload.gender.strip()
    current_user.address = payload.address.strip()
    db.commit()
    db.refresh(current_user)
    return build_user_out(db, current_user)


@router.post("/profile-image", response_model=schemas.UserOut)
async def upload_own_profile_image(
    file: UploadFile = File(...),
    original: Optional[UploadFile] = File(None),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """`file` = the cropped picture shown everywhere; `original` (optional) = the
    full uncropped upload, opened when someone clicks the picture."""
    prefix = f"profile_{current_user.id}"
    url, original_url = await save_image_pair(file, original, prefix, settings.upload_dir)
    old = [current_user.profile_image_url, getattr(current_user, "profile_image_original_url", "")]
    current_user.profile_image_url = url
    current_user.profile_image_original_url = original_url
    db.commit()
    db.refresh(current_user)
    keep = {os.path.join(settings.upload_dir, os.path.basename(x)) for x in (url, original_url) if x}
    for item in old:
        remove_old_upload(settings.upload_dir, item, prefix + "_", keep)
    return build_user_out(db, current_user)


@router.post("/logout")
def logout(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    # this token stops working now, not only when it expires
    if credentials is not None:
        revoke_token(credentials.credentials, db)
    open_sessions = db.query(models.ExecutiveSession).filter(
        models.ExecutiveSession.user_id == current_user.id,
        models.ExecutiveSession.logout_at.is_(None),
    ).all()
    for session in open_sessions:
        session.logout_at = session.last_heartbeat_at or bd_now()
    db.commit()
    return {"ok": True}


@router.post("/change-password")
def change_own_password(
    payload: schemas.ChangeOwnPasswordRequest,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="বর্তমান পাসওয়ার্ড ভুল")  # 401 would log the user out
    validate_new_password(payload.new_password)
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    # older sessions (other devices) stop working; this one gets a fresh token
    return {"ok": True, "access_token": create_access_token(current_user.id, current_user.role, current_user.password_hash)}
