
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..database import get_db

router = APIRouter(prefix="/api/notifications", tags=["notifications"])
RETENTION_DAYS = 90


def purge_expired_notifications(db: Session) -> None:
    cutoff = (datetime.now(models.BD_TZ) - timedelta(days=RETENTION_DAYS)).replace(tzinfo=None)
    deleted = db.query(models.Notification).filter(models.Notification.created_at < cutoff).delete(
        synchronize_session=False
    )
    if deleted:
        db.commit()


def task_url(task) -> str:
    """Link to this one task: the Tasks page with the tab it is in, searched
    by the guest's phone (or the task title) so the task shows at once."""
    from urllib.parse import quote

    if task is None:
        return "/admin/tasks"
    if task.status == "completed":
        tab = "completed"
    elif task.followup_id:
        tab = "followups"
    else:
        tab = "pending"
    customer = getattr(task, "customer", None)
    key = (getattr(customer, "mobile", "") or "") or str((task.manual_lead_data or {}).get("mobile") or "") or (task.title or "")
    return f"/admin/tasks?tab={tab}&q={quote(key.replace('Manual lead — ', ''))}"


def notify(
    db: Session,
    user_id: str,
    message: str,
    type_: str = "general",
    target_url: str | None = None,
) -> None:
    if not user_id:
        return
    db.add(
        models.Notification(
            user_id=user_id,
            message=message,
            type=type_,
            target_url=target_url,
            actor_id=db.info.get("qf_actor_id"),
        )
    )
    # also to the person's phone / computer (Web Push), once this is committed
    from .. import web_push
    web_push.queue(db, user_id, message, target_url, type_)


HIDDEN_TYPES = ("social_message", "social_comment")  # Social Inbox messages / comments: not shown in the bell


@router.get("", response_model=list[schemas.NotificationOut])
def list_notifications(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    purge_expired_notifications(db)
    rows = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == current_user.id, models.Notification.type.not_in(HIDDEN_TYPES))
        .order_by(models.Notification.created_at.desc(), models.Notification.id.desc())
        .limit(50)
        .all()
    )
    actors = {u.id: u for u in db.query(models.User).filter(
        models.User.id.in_({n.actor_id for n in rows if n.actor_id})).all()} if any(n.actor_id for n in rows) else {}
    out = []
    for n in rows:
        item = schemas.NotificationOut.model_validate(n)
        actor = actors.get(n.actor_id)
        if actor is not None and actor.id != current_user.id:
            item.actor_name = actor.name
            item.actor_image_url = actor.profile_image_url or ""
        out.append(item)
    return out


def _same_place(target: str, current: str) -> bool:
    """Is the page the user is on the place this notification points to?
    Same path, and every query value of the link is on the page too."""
    from urllib.parse import parse_qsl, urlsplit

    t, c = urlsplit(target or ""), urlsplit(current or "")
    if not t.path or t.path.rstrip("/") != c.path.rstrip("/"):
        return False
    have = dict(parse_qsl(c.query))
    return all(have.get(k) == v for k, v in parse_qsl(t.query))


@router.post("/seen")
def mark_seen_by_url(payload: dict, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The user opened a page directly (not through the bell): notifications
    that point to this very page count as seen."""
    url = str((payload or {}).get("url") or "")[:2000]
    rows = db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id, models.Notification.is_read.is_(False),
        models.Notification.target_url.is_not(None),
    ).limit(500).all()
    hit = [n for n in rows if _same_place(n.target_url, url)]
    for n in hit:
        n.is_read = True
    if hit:
        db.commit()
    return {"marked": len(hit)}


@router.get("/push/public-key")
def push_public_key(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    from .. import web_push

    return {"public_key": web_push.vapid_keys(db)["public_key"]}


@router.post("/push/subscribe")
def push_subscribe(payload: dict, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """This browser wants notifications for the logged-in user (a device used
    by someone else before now belongs to this user)."""
    sub = (payload or {}).get("subscription") or payload or {}
    endpoint = str(sub.get("endpoint") or "")[:4000]
    keys = sub.get("keys") or {}
    if not endpoint.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(status_code=400, detail="সাবস্ক্রিপশন সঠিক নয়")
    row = db.query(models.PushSubscription).filter(models.PushSubscription.endpoint == endpoint).first()
    if row is None:
        row = models.PushSubscription(endpoint=endpoint)
        db.add(row)
    row.user_id, row.p256dh, row.auth = current_user.id, str(keys["p256dh"])[:300], str(keys["auth"])[:300]
    row.user_agent = str((payload or {}).get("user_agent") or "")[:300]
    db.commit()
    return {"ok": True}


@router.post("/push/unsubscribe")
def push_unsubscribe(payload: dict, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    endpoint = str((payload or {}).get("endpoint") or "")
    db.query(models.PushSubscription).filter(models.PushSubscription.endpoint == endpoint,
                                             models.PushSubscription.user_id == current_user.id).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    purge_expired_notifications(db)
    count = (
        db.query(models.Notification)
        .filter(models.Notification.user_id == current_user.id, models.Notification.is_read.is_(False),
                models.Notification.type.not_in(HIDDEN_TYPES))
        .count()
    )
    return {"count": count}


@router.post("/mark-read")
def mark_read(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id, models.Notification.is_read.is_(False)
    ).update({"is_read": True})
    db.commit()
    return {"ok": True}


@router.post("/{notification_id}/read", response_model=schemas.NotificationOut)
def mark_one_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    notification = (
        db.query(models.Notification)
        .filter(
            models.Notification.id == notification_id,
            models.Notification.user_id == current_user.id,
        )
        .first()
    )
    if notification is None:
        raise HTTPException(status_code=404, detail="নোটিফিকেশন পাওয়া যায়নি")
    notification.is_read = True
    db.commit()
    db.refresh(notification)
    return notification
