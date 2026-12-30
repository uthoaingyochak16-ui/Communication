import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import and_, or_, func
from sqlalchemy.orm import Session

from .. import models, schemas
from ..config import settings
from ..database import get_db
from ..permissions import get_effective_permissions, get_memberships, require_perm
from ..rate_limit import rate_limiter
from ..realtime import broker
from ..models import bd_now

router = APIRouter(prefix="/api/chat", tags=["chat"])

# Direct chat, group chat and notices are kept for ever: only a person deletes them (no time limit).
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_FILE_BYTES = 30 * 1024 * 1024
# files people may share in chat (anything else — .html, .svg, .js … — is refused:
# it would run as this site when opened)
FILE_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".txt", ".zip", ".rar", ".7z",
                   ".mp3", ".m4a", ".wav", ".ogg", ".mp4", ".mov", ".webm", ".odt", ".ods"}
from ..upload_compression import read_upload, remove_upload, upload_exists  # noqa: E402

ATTACHMENT_RE = __import__("re").compile(r"^/uploads/chat_[A-Za-z0-9-]+_[0-9a-f]{12}\.[a-z0-9]{1,10}$")


def _checked_attachment(url: Optional[str], owner_id: Optional[str] = None) -> Optional[str]:
    """Only a file this server's chat upload issued can be attached."""
    if not url:
        return None
    if not ATTACHMENT_RE.match(url):
        raise HTTPException(status_code=400, detail="সংযুক্তি সঠিক নয় — আগে ফাইল আপলোড করুন")
    path = _attachment_path(url)
    if not path or not upload_exists(path) or (owner_id and not os.path.basename(path).startswith(f"chat_{owner_id}_")):
        raise HTTPException(400, "নিজের আপলোড করা ফাইল যুক্ত করুন")
    return url


def _attachment_path(url: str) -> Optional[str]:
    """Absolute path of an attachment inside UPLOAD_DIR (never outside it)."""
    if not url or not ATTACHMENT_RE.match(url):
        return None
    base = os.path.realpath(settings.upload_dir)
    path = os.path.realpath(os.path.join(base, os.path.basename(url)))
    return path if path.startswith(base + os.sep) else None
THUMB_EDGE = 720  # px — chat bubbles show this preview; the viewer/download use the original


def _thumb_name(url: str) -> Optional[str]:
    base = os.path.basename(url or "")
    stem, ext = os.path.splitext(base)
    if not base.startswith("chat_") or ext.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        return None  # GIF keeps its animation: shown as it is
    return f"thumb_{stem}.webp"


def make_thumb(url: str) -> Optional[str]:
    """A small WebP preview next to the original (never replaces it)."""
    name = _thumb_name(url)
    path = _attachment_path(url)
    if not name or not path or not os.path.isfile(path):
        return None
    target = os.path.join(os.path.dirname(path), name)
    if not os.path.isfile(target):
        try:
            from PIL import Image, ImageOps
            with Image.open(path) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((THUMB_EDGE, THUMB_EDGE))
                if image.mode not in ("RGB", "RGBA"):
                    image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                image.save(target, "WEBP", quality=78, method=4)
        except Exception:
            return None
    return f"/uploads/{name}"


def _thumb_url(m) -> Optional[str]:
    if m.deleted_at or (m.kind or "") != "image" or not m.attachment_url:
        return None
    return make_thumb(m.attachment_url)


MAX_ATTACHMENTS = 30
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _stored_attachments(m) -> list[dict]:
    """Every file of a message: the list, or the single attachment of an older one."""
    if m.attachments:
        return list(m.attachments)
    if m.attachment_url:
        return [{"url": m.attachment_url, "name": m.attachment_name or "", "size": m.attachment_size,
                 "mime": m.attachment_mime or "", "kind": "image" if (m.kind or "") == "image" else "file"}]
    return []


def _attachments_out(m) -> list[schemas.ChatAttachment]:
    if m.deleted_at:
        return []
    return [
        schemas.ChatAttachment(**item, thumb_url=make_thumb(item["url"]) if item.get("kind") == "image" else None)
        for item in _stored_attachments(m)
    ]


def _checked_attachments(payload: schemas.ChatSend, owner_id: Optional[str]) -> list[dict]:
    """The files of a send: several (one bubble) or the single legacy attachment."""
    items = payload.attachments or (
        [schemas.ChatAttachment(url=payload.attachment_url, name=payload.attachment_name or "",
                                size=payload.attachment_size, mime=payload.attachment_mime or "", kind=payload.kind)]
        if payload.attachment_url else []
    )
    if len(items) > MAX_ATTACHMENTS:
        raise HTTPException(400, f"একবারে সর্বোচ্চ {MAX_ATTACHMENTS}টি ফাইল পাঠানো যায়")
    checked, seen = [], set()
    for item in items:
        url = _checked_attachment(item.url, owner_id)
        if url in seen:
            continue
        seen.add(url)
        # the stored file's real extension decides how it is shown, not the client's word
        kind = "image" if os.path.splitext(url)[1].lower() in IMAGE_EXTENSIONS else "file"
        checked.append({"url": url, "name": (item.name or os.path.basename(url))[:255],
                        "size": item.size, "mime": (item.mime or "")[:120], "kind": kind})
    return checked


def _attachment_columns(items: list[dict]) -> dict:
    """Column values for a new message: the first file stays in attachment_* too."""
    if not items:
        return {"kind": "text"}
    first = items[0]
    return {
        "kind": first["kind"],
        "attachment_url": first["url"],
        "attachment_name": first["name"],
        "attachment_size": first["size"],
        "attachment_mime": first["mime"],
        "attachments": items,
    }


def _attachment_preview(body: str, items: list[dict]) -> str:
    if body:
        return body
    if len(items) > 1:
        return f"📎 {len(items)}টি ফাইল"
    return "📎 Attachment"


IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def _pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


# ── sending from code (Hermes chat → /team: one message to many people / groups, as the person who sends it) ──
def post_direct(db: Session, sender: models.User, peer_id: str, body: str,
                attachments: Optional[list[dict]] = None) -> None:
    """A direct message from `sender` to `peer_id`, exactly like the chat's send button (bell, push, live)."""
    if peer_id == sender.id:
        raise ValueError("নিজেকে মেসেজ পাঠানো যায় না")
    peer = db.query(models.User).filter(models.User.id == peer_id, models.User.is_active.is_(True)).first()
    if peer is None:
        raise ValueError("ইউজার পাওয়া যায়নি / সক্রিয় নন")
    a, b = _pair(sender.id, peer.id)
    conv = db.query(models.ChatConversation).filter_by(user_a_id=a, user_b_id=b).first()
    if conv is None:
        conv = models.ChatConversation(user_a_id=a, user_b_id=b)
        db.add(conv)
        db.flush()
    items = attachments or []
    message = models.ChatMessage(conversation_id=conv.id, sender_id=sender.id, body=body,
                                 **_attachment_columns(items))
    db.add(message)
    conv.last_message_at = bd_now()
    _notify_recipient(db, conv, sender, _attachment_preview(body, items))
    db.commit()
    db.refresh(message)
    broker.publish_from_sync({"type": "chat_message", "target_user_ids": [conv.user_a_id, conv.user_b_id],
                              "conversation_id": conv.id, "message": _msg_out(message, {}).model_dump(mode="json")})


def post_group(db: Session, sender: models.User, group_id: str, body: str,
               attachments: Optional[list[dict]] = None) -> int:
    """A message from `sender` into a group's chat (member or Super Admin only). Returns how many members get it."""
    group = db.query(models.Group).filter(models.Group.id == group_id, models.Group.is_active.is_(True)).first()
    if group is None:
        raise ValueError("গ্রুপ পাওয়া যায়নি")
    if not sender.is_super_admin and not db.query(models.GroupMember).filter(
            models.GroupMember.group_id == group_id, models.GroupMember.user_id == sender.id).first():
        raise ValueError("আপনি এই গ্রুপের সদস্য নন")
    items = attachments or []
    message = models.GroupMessage(group_id=group_id, sender_id=sender.id, body=body,
                                  **_attachment_columns(items))
    db.add(message)
    db.flush()
    member_ids = [m.user_id for m in db.query(models.GroupMember).filter(models.GroupMember.group_id == group_id).all()
                  if m.user_id != sender.id]
    message.receipts = {uid: {} for uid in member_ids}
    from .. import web_push

    preview = _attachment_preview(body, items)[:60]
    for uid in member_ids:
        text = f"{sender.name} — {group.name}: {preview}"
        db.add(models.Notification(user_id=uid, message=text, type="group_message", target_url=f"/admin/chat?g={group_id}",
                                   actor_id=sender.id))
        web_push.queue(db, uid, text, f"/admin/chat?g={group_id}", "group_message")
    db.commit()
    db.refresh(message)
    broker.publish_from_sync({"type": "group_message", "target_user_ids": member_ids + [sender.id], "group_id": group_id,
                              "message": _group_msg_out(message, {}).model_dump(mode="json")})
    return len(member_ids)


def _quote_out(q, sender_name: str = "") -> Optional[dict]:
    if q is None:
        return None
    items = _stored_attachments(q)
    body = "" if q.deleted_at else (q.body or "")
    if not body and items and not q.deleted_at:
        body = "📷 ছবি" if items[0].get("kind") == "image" else f"📎 {items[0].get('name') or 'ফাইল'}"
    return {"id": q.id, "sender_id": q.sender_id, "sender_name": sender_name, "body": body[:200],
            "kind": q.kind or "text", "deleted": bool(q.deleted_at)}


def _quotes(db: Session, model, rows) -> dict:
    """id -> quote dict for every message these rows answer."""
    ids = {m.reply_to_id for m in rows if getattr(m, "reply_to_id", None)}
    if not ids:
        return {}
    quoted = db.query(model).filter(model.id.in_(ids)).all()
    names = {u.id: u.name or u.username or "" for u in db.query(models.User).filter(
        models.User.id.in_({q.sender_id for q in quoted} or {""})).all()}
    return {q.id: _quote_out(q, names.get(q.sender_id, "")) for q in quoted}


def _msg_out(m: models.ChatMessage, quotes: Optional[dict] = None) -> schemas.ChatMessageOut:
    return schemas.ChatMessageOut(
        id=m.id,
        conversation_id=m.conversation_id,
        sender_id=m.sender_id,
        body=m.body,
        kind=m.kind or "text",
        attachment_url=None if m.deleted_at else m.attachment_url,
        attachment_name=m.attachment_name,
        attachment_size=m.attachment_size,
        attachment_mime=m.attachment_mime,
        thumb_url=_thumb_url(m),
        attachments=_attachments_out(m),
        created_at=m.created_at,
        read_at=m.read_at,
        delivered_at=m.delivered_at,
        edited_at=m.edited_at, deleted_at=m.deleted_at, reactions=m.reactions or {},
        reply_to=(quotes or {}).get(m.reply_to_id) if m.reply_to_id else None,
        forwarded=bool(m.forwarded), pinned_at=None if m.deleted_at else m.pinned_at, pinned_by=m.pinned_by,
    )


def _peer_id(conv: models.ChatConversation, me: str) -> str:
    return conv.user_b_id if conv.user_a_id == me else conv.user_a_id


def _conv_out(db: Session, conv: models.ChatConversation, me: models.User) -> schemas.ChatConversationOut:
    peer = db.query(models.User).filter(models.User.id == _peer_id(conv, me.id)).first()
    last = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.conversation_id == conv.id)
        .order_by(models.ChatMessage.id.desc())
        .first()
    )
    unread = (
        db.query(models.ChatMessage)
        .filter(
            models.ChatMessage.conversation_id == conv.id,
            models.ChatMessage.sender_id != me.id,
            models.ChatMessage.read_at.is_(None),
        )
        .count()
    )
    pinned = db.query(models.ChatPin.id).filter_by(user_id=me.id, kind="direct", ref_id=str(conv.id)).first() is not None
    return schemas.ChatConversationOut(
        pinned=pinned,
        id=conv.id,
        peer=schemas.ChatPeer(
            id=peer.id if peer else "",
            name=peer.name if peer else "Deleted user",
            designation=(peer.designation if peer else "") or "",
            profile_image_url=(peer.profile_image_url if peer else "") or "",
        ),
        last_message=_msg_out(last) if last else None,
        unread_count=unread,
        last_message_at=conv.last_message_at,
    )


def _get_my_conversation(db: Session, conv_id: int, me: models.User) -> models.ChatConversation:
    conv = db.query(models.ChatConversation).filter(models.ChatConversation.id == conv_id).first()
    if conv is None or me.id not in (conv.user_a_id, conv.user_b_id):
        raise HTTPException(status_code=404, detail="কথোপকথন পাওয়া যায়নি")
    return conv


def _chat_url(conv_id: int) -> str:
    return f"/admin/chat?c={conv_id}"


def _notify_recipient(db: Session, conv: models.ChatConversation, sender: models.User, body: str) -> None:
    """One bell notification per conversation: repeated messages update it instead of piling up."""
    recipient_id = _peer_id(conv, sender.id)
    url = _chat_url(conv.id)
    unread = (
        db.query(models.ChatMessage)
        .filter(
            models.ChatMessage.conversation_id == conv.id,
            models.ChatMessage.sender_id == sender.id,
            models.ChatMessage.read_at.is_(None),
        )
        .count()
        + 1  # the message being sent right now
    )
    shown = body or "📎 Attachment"  # callers pass the attachment preview
    preview = shown if len(shown) <= 60 else shown[:57] + "…"
    text = f"{sender.name}: {preview}" if unread == 1 else f"{sender.name} আপনাকে {unread}টি নতুন মেসেজ পাঠিয়েছেন"
    existing = (
        db.query(models.Notification)
        .filter(
            models.Notification.user_id == recipient_id,
            models.Notification.type == "chat_message",
            models.Notification.target_url == url,
            models.Notification.is_read.is_(False),
        )
        .first()
    )
    if existing is not None:
        # the same unread notification is refreshed — its new time makes it pop up again
        existing.message = text
        existing.actor_id = sender.id
        existing.created_at = bd_now()
    else:
        db.add(models.Notification(user_id=recipient_id, message=text, type="chat_message", target_url=url,
                                   actor_id=sender.id))
    # to the phone too (Web Push), like every other notification
    from .. import web_push
    web_push.queue(db, recipient_id, text, url, "chat_message")


@router.get("/conversations", response_model=list[schemas.ChatConversationOut])
def list_conversations(db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    convs = (
        db.query(models.ChatConversation)
        .filter(or_(models.ChatConversation.user_a_id == me.id, models.ChatConversation.user_b_id == me.id))
        .order_by(models.ChatConversation.last_message_at.desc())
        .all()
    )
    return [_conv_out(db, c, me) for c in convs]


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    conv_ids = [
        c.id
        for c in db.query(models.ChatConversation.id)
        .filter(or_(models.ChatConversation.user_a_id == me.id, models.ChatConversation.user_b_id == me.id))
        .all()
    ]
    direct_count = (
        db.query(models.ChatMessage)
        .filter(
            models.ChatMessage.conversation_id.in_(conv_ids),
            models.ChatMessage.sender_id != me.id,
            models.ChatMessage.read_at.is_(None),
        )
        .count()
        if conv_ids
        else 0
    )

    group_count = 0
    for group_id in _my_active_group_ids(db, me):
        read_row = (
            db.query(models.GroupMessageRead)
            .filter(models.GroupMessageRead.group_id == group_id, models.GroupMessageRead.user_id == me.id)
            .first()
        )
        last_read = read_row.last_read_message_id if read_row else 0
        group_count += (
            db.query(models.GroupMessage)
            .filter(
                models.GroupMessage.group_id == group_id,
                models.GroupMessage.id > last_read,
                models.GroupMessage.sender_id != me.id,
            )
            .count()
        )

    broadcast_row = db.query(models.BroadcastMessageRead).filter(models.BroadcastMessageRead.user_id == me.id).first()
    broadcast_last_read = broadcast_row.last_read_message_id if broadcast_row else 0
    broadcast_count = (
        db.query(models.BroadcastMessage)
        .filter(models.BroadcastMessage.id > broadcast_last_read, models.BroadcastMessage.sender_id != me.id)
        .count()
    )

    return {
        "count": direct_count + group_count + broadcast_count,
        "direct_count": direct_count,
        "group_count": group_count,
        "broadcast_count": broadcast_count,
    }


@router.post("/conversations", response_model=schemas.ChatConversationOut)
def start_conversation(
    payload: schemas.ChatStart,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    if payload.user_id == me.id:
        raise HTTPException(status_code=400, detail="নিজের সাথে চ্যাট করা যায় না")
    peer = db.query(models.User).filter(models.User.id == payload.user_id, models.User.is_active.is_(True)).first()
    if peer is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    a, b = _pair(me.id, peer.id)
    conv = db.query(models.ChatConversation).filter_by(user_a_id=a, user_b_id=b).first()
    if conv is None:
        conv = models.ChatConversation(user_a_id=a, user_b_id=b)
        db.add(conv)
        db.commit()
        db.refresh(conv)
    return _conv_out(db, conv, me)


@router.get("/conversations/{conv_id}/messages", response_model=list[schemas.ChatMessageOut])
def list_messages(
    conv_id: int,
    before_id: Optional[int] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    _get_my_conversation(db, conv_id, me)
    query = db.query(models.ChatMessage).filter(models.ChatMessage.conversation_id == conv_id)
    if before_id:
        query = query.filter(models.ChatMessage.id < before_id)
    rows = query.order_by(models.ChatMessage.id.desc()).limit(max(1, min(limit, 100))).all()
    quotes = _quotes(db, models.ChatMessage, rows)
    return [_msg_out(m, quotes) for m in reversed(rows)]


@router.get("/conversations/{conv_id}/pinned", response_model=list[schemas.ChatMessageOut])
def pinned_direct(conv_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    """The messages pinned in this chat (also those older than the loaded page), newest pin first."""
    _get_my_conversation(db, conv_id, me)
    rows = (db.query(models.ChatMessage)
            .filter(models.ChatMessage.conversation_id == conv_id, models.ChatMessage.pinned_at.isnot(None),
                    models.ChatMessage.deleted_at.is_(None))
            .order_by(models.ChatMessage.pinned_at.desc()).limit(20).all())
    return [_msg_out(m) for m in rows]


@router.post("/conversations/{conv_id}/messages", response_model=schemas.ChatMessageOut)
def send_message(
    conv_id: int,
    payload: schemas.ChatSend,
    request: Request,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    rate_limiter.check(request, scope=f"chat:{me.id}", limit=60, window_seconds=60)
    conv = _get_my_conversation(db, conv_id, me)
    body = payload.body.strip()
    items = _checked_attachments(payload, me.id)
    if not body and not items:
        raise HTTPException(status_code=400, detail="মেসেজ খালি রাখা যাবে না")
    message = models.ChatMessage(conversation_id=conv.id, sender_id=me.id, body=body, **_attachment_columns(items),
                                 reply_to_id=_reply_id(db, models.ChatMessage, payload.reply_to_id, conversation_id=conv.id))
    db.add(message)
    conv.last_message_at = bd_now()
    _notify_recipient(db, conv, me, _attachment_preview(body, items))
    db.commit()
    db.refresh(message)
    out = _msg_out(message, _quotes(db, models.ChatMessage, [message]))
    broker.publish_from_sync(
        {
            "type": "chat_message",
            "target_user_ids": [conv.user_a_id, conv.user_b_id],
            "conversation_id": conv.id,
            "message": out.model_dump(mode="json"),
        }
    )
    return out


@router.post("/conversations/{conv_id}/read")
def mark_read(conv_id: int, payload: schemas.ChatRead = schemas.ChatRead(), db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    conv = _get_my_conversation(db, conv_id, me)
    now = bd_now()
    updated = (
        db.query(models.ChatMessage)
        .filter(
            models.ChatMessage.conversation_id == conv.id,
            models.ChatMessage.sender_id != me.id,
            models.ChatMessage.read_at.is_(None),
            models.ChatMessage.id <= payload.through_id if payload.through_id is not None else True,
        )
        .update({"read_at": now, "delivered_at": func.coalesce(models.ChatMessage.delivered_at, now)}, synchronize_session=False)
    )
    remaining = db.query(models.ChatMessage.id).filter(models.ChatMessage.conversation_id == conv.id, models.ChatMessage.sender_id != me.id, models.ChatMessage.read_at.is_(None)).first()
    if not remaining:
        db.query(models.Notification).filter(
            models.Notification.user_id == me.id,
            models.Notification.type == "chat_message",
            models.Notification.target_url == _chat_url(conv.id),
            models.Notification.is_read.is_(False),
        ).update({"is_read": True}, synchronize_session=False)
    db.commit()
    if updated:
        broker.publish_from_sync(
            {
                "type": "chat_read",
                "target_user_ids": [conv.user_a_id, conv.user_b_id],
                "conversation_id": conv.id,
                "reader_id": me.id,
                "through_id": payload.through_id,
                "read_at": now.isoformat(),
            }
        )
    return {"ok": True, "updated": updated}


# ── Attachments ──────────────────────────────────────────────────────────


@router.post("/upload")
async def upload_attachment(
    file: UploadFile = File(...),
    request: Request = None,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    rate_limiter.check(request, scope=f"chat-upload:{me.id}", limit=30, window_seconds=60)
    content_type = file.content_type or ""
    is_image = content_type in IMAGE_TYPES
    max_bytes = MAX_IMAGE_BYTES if is_image else MAX_FILE_BYTES
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        limit_mb = 15 if is_image else 30
        raise HTTPException(status_code=400, detail=f"সর্বোচ্চ {limit_mb} MB পর্যন্ত আপলোড করা যাবে")

    os.makedirs(settings.upload_dir, exist_ok=True)
    extension = IMAGE_TYPES.get(content_type)
    if not extension:
        extension = os.path.splitext(file.filename or "")[1].lower()[:10]
        if extension not in FILE_EXTENSIONS:
            raise HTTPException(status_code=400, detail="এই ধরনের ফাইল পাঠানো যায় না (PDF, Word, Excel, ছবি, zip, অডিও/ভিডিও দিন)")
    else:
        from ..image_utils import validate_image_upload
        validate_image_upload(content, content_type, max_bytes=MAX_IMAGE_BYTES)
        # Inspect without re-encoding: preserve animation, EXIF and exact bytes.
        import io
        from PIL import Image
        with Image.open(io.BytesIO(content)) as image:
            actual_type = Image.MIME.get(image.format)
        if actual_type != content_type:
            raise HTTPException(400, "ছবির আসল format ও ঘোষিত format মেলেনি")
    filename = f"chat_{me.id}_{uuid.uuid4().hex[:12]}{extension}"
    destination = os.path.join(settings.upload_dir, filename)
    with open(destination, "wb") as out:
        out.write(content)

    url = f"/uploads/{filename}"
    return {
        "url": url,
        "thumb_url": make_thumb(url) if is_image else None,
        "name": file.filename or filename,
        "size": len(content),
        "mime": content_type,
        "kind": "image" if is_image else "file",
    }


# ── Group chat ───────────────────────────────────────────────────────────


def _reply_id(db: Session, model, reply_to_id: Optional[int], **same_chat) -> Optional[int]:
    """A reply may only quote a message of the same chat."""
    if not reply_to_id:
        return None
    query = db.query(model.id).filter(model.id == reply_to_id)
    for column, value in same_chat.items():
        query = query.filter(getattr(model, column) == value)
    if query.first() is None:
        raise HTTPException(400, "যে বার্তার উত্তর দিচ্ছেন সেটি এই চ্যাটে নেই")
    return reply_to_id


def _my_active_group_ids(db: Session, me: models.User) -> list[str]:
    if me.is_super_admin:
        return [group_id for (group_id,) in db.query(models.Group.id).filter(models.Group.is_active.is_(True)).all()]
    return [
        m.group_id
        for m in get_memberships(db, me.id)
    ]


def _group_msg_out(m: models.GroupMessage, quotes: Optional[dict] = None) -> schemas.GroupMessageOut:
    return schemas.GroupMessageOut(
        id=m.id,
        group_id=m.group_id,
        sender_id=m.sender_id,
        sender_name=m.sender.name if m.sender else "",
        sender_image_url=(m.sender.profile_image_url if m.sender else "") or "",
        body=m.body,
        kind=m.kind or "text",
        attachment_url=None if m.deleted_at else m.attachment_url,
        attachment_name=m.attachment_name,
        attachment_size=m.attachment_size,
        attachment_mime=m.attachment_mime,
        thumb_url=_thumb_url(m),
        attachments=_attachments_out(m),
        created_at=m.created_at,
        edited_at=m.edited_at, deleted_at=m.deleted_at,
        reactions=m.reactions or {}, receipts=m.receipts or {},
        reply_to=(quotes or {}).get(m.reply_to_id) if m.reply_to_id else None,
        forwarded=bool(m.forwarded), pinned_at=None if m.deleted_at else m.pinned_at, pinned_by=m.pinned_by,
    )


def _group_read_row(db: Session, group_id: str, user_id: str) -> models.GroupMessageRead:
    row = (
        db.query(models.GroupMessageRead)
        .filter(models.GroupMessageRead.group_id == group_id, models.GroupMessageRead.user_id == user_id)
        .first()
    )
    if row is None:
        row = models.GroupMessageRead(group_id=group_id, user_id=user_id, last_read_message_id=0)
        db.add(row)
        db.flush()
    return row


@router.get("/groups", response_model=list[schemas.GroupThreadOut])
def list_group_threads(db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    group_ids = _my_active_group_ids(db, me)
    if not group_ids:
        return []
    groups = db.query(models.Group).filter(models.Group.id.in_(group_ids), models.Group.is_active.is_(True)).all()
    out = []
    for group in groups:
        last = (
            db.query(models.GroupMessage)
            .filter(models.GroupMessage.group_id == group.id)
            .order_by(models.GroupMessage.id.desc())
            .first()
        )
        read_row = _group_read_row(db, group.id, me.id)
        unread = (
            db.query(models.GroupMessage)
            .filter(
                models.GroupMessage.group_id == group.id,
                models.GroupMessage.id > read_row.last_read_message_id,
                models.GroupMessage.sender_id != me.id,
            )
            .count()
        )
        out.append(
            schemas.GroupThreadOut(
                group_id=group.id,
                group_name=group.name,
                image_url=group.image_url or "",
                last_message=_group_msg_out(last) if last else None,
                unread_count=unread,
            )
        )
    db.commit()
    pins = {ref for (ref,) in db.query(models.ChatPin.ref_id).filter_by(user_id=me.id, kind="group").all()}
    for thread in out:
        thread.pinned = thread.group_id in pins
    out.sort(key=lambda t: t.last_message.created_at if t.last_message else datetime.min, reverse=True)
    return out


def _require_group_member(db: Session, group_id: str, me: models.User) -> None:
    group = (
        db.query(models.Group)
        .filter(models.Group.id == group_id, models.Group.is_active.is_(True))
        .first()
    )
    if group is None:
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    if me.is_super_admin:
        return
    member = (
        db.query(models.GroupMember)
        .filter(models.GroupMember.group_id == group_id, models.GroupMember.user_id == me.id)
        .first()
    )
    if member is None:
        raise HTTPException(status_code=403, detail="আপনি এই গ্রুপের সদস্য নন")


@router.get("/groups/{group_id}/messages", response_model=list[schemas.GroupMessageOut])
def list_group_messages(
    group_id: str,
    before_id: Optional[int] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    _require_group_member(db, group_id, me)
    query = db.query(models.GroupMessage).filter(models.GroupMessage.group_id == group_id)
    if before_id:
        query = query.filter(models.GroupMessage.id < before_id)
    rows = query.order_by(models.GroupMessage.id.desc()).limit(max(1, min(limit, 100))).all()
    quotes = _quotes(db, models.GroupMessage, rows)
    return [_group_msg_out(m, quotes) for m in reversed(rows)]


@router.get("/groups/{group_id}/pinned", response_model=list[schemas.GroupMessageOut])
def pinned_group(group_id: str, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    _require_group_member(db, group_id, me)
    rows = (db.query(models.GroupMessage)
            .filter(models.GroupMessage.group_id == group_id, models.GroupMessage.pinned_at.isnot(None),
                    models.GroupMessage.deleted_at.is_(None))
            .order_by(models.GroupMessage.pinned_at.desc()).limit(20).all())
    return [_group_msg_out(m) for m in rows]


@router.post("/groups/{group_id}/messages", response_model=schemas.GroupMessageOut)
def send_group_message(
    group_id: str,
    payload: schemas.ChatSend,
    request: Request,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    _require_group_member(db, group_id, me)
    rate_limiter.check(request, scope=f"chat:{me.id}", limit=60, window_seconds=60)
    body = payload.body.strip()
    items = _checked_attachments(payload, me.id)
    if not body and not items:
        raise HTTPException(status_code=400, detail="মেসেজ খালি রাখা যাবে না")
    message = models.GroupMessage(group_id=group_id, sender_id=me.id, body=body, **_attachment_columns(items),
                                  reply_to_id=_reply_id(db, models.GroupMessage, payload.reply_to_id, group_id=group_id))
    db.add(message)
    db.flush()
    preview = _attachment_preview(body, items)[:60]

    member_ids = [
        m.user_id
        for m in db.query(models.GroupMember).filter(models.GroupMember.group_id == group_id).all()
        if m.user_id != me.id
    ]
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    message.receipts = {uid: {} for uid in member_ids}
    for uid in member_ids:
        db.add(
            models.Notification(
                user_id=uid,
                message=f"{me.name} — {group.name if group else 'Group'}: {preview}",
                type="group_message",
                target_url=f"/admin/chat?g={group_id}",
                actor_id=me.id,
            )
        )
        from .. import web_push
        web_push.queue(db, uid, f"{me.name} — {group.name if group else 'Group'}: {preview}",
                       f"/admin/chat?g={group_id}", "group_message")
    db.commit()
    db.refresh(message)
    out = _group_msg_out(message, _quotes(db, models.GroupMessage, [message]))
    broker.publish_from_sync(
        {
            "type": "group_message",
            "target_user_ids": member_ids + [me.id],
            "group_id": group_id,
            "message": out.model_dump(mode="json"),
        }
    )
    return out


@router.post("/groups/{group_id}/read")
def mark_group_read(group_id: str, payload: schemas.ChatRead = schemas.ChatRead(), db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    _require_group_member(db, group_id, me)
    last = (
        db.query(models.GroupMessage.id)
        .filter(models.GroupMessage.group_id == group_id)
        .filter(models.GroupMessage.id <= payload.through_id if payload.through_id is not None else True)
        .order_by(models.GroupMessage.id.desc())
        .first()
    )
    row = _group_read_row(db, group_id, me.id)
    if last:
        row.last_read_message_id = max(row.last_read_message_id, last[0])
    # the group's message notifications count as seen too
    remaining = db.query(models.GroupMessage.id).filter(models.GroupMessage.group_id == group_id, models.GroupMessage.sender_id != me.id, models.GroupMessage.id > row.last_read_message_id).first()
    if not remaining:
        db.query(models.Notification).filter(
            models.Notification.user_id == me.id, models.Notification.type == "group_message",
            models.Notification.target_url == f"/admin/chat?g={group_id}", models.Notification.is_read.is_(False),
        ).update({"is_read": True}, synchronize_session=False)
    db.commit()
    rows = db.query(models.GroupMessage).filter(models.GroupMessage.group_id == group_id, models.GroupMessage.id <= row.last_read_message_id, models.GroupMessage.sender_id != me.id).with_for_update().all()
    changed = []
    for message in rows:
        receipts = dict(message.receipts or {})
        if me.id in receipts and not receipts[me.id].get("read_at"):
            receipts[me.id] = {**receipts[me.id], "delivered_at": receipts[me.id].get("delivered_at") or bd_now().isoformat(), "read_at": bd_now().isoformat()}
            message.receipts = receipts
            changed.append(message)
    db.commit()
    for message in changed:
        _publish_message(db, message, "group")
    return {"ok": True}


# ── Broadcast (org-wide notices) ────────────────────────────────────────


def _publish_message(db: Session, message, scope: str):
    if scope == "direct":
        conv = message.conversation
        targets = [conv.user_a_id, conv.user_b_id]
        data = {"conversation_id": conv.id, "message": _msg_out(message, _quotes(db, models.ChatMessage, [message])).model_dump(mode="json")}
    else:
        targets = [uid for (uid,) in db.query(models.GroupMember.user_id).filter_by(group_id=message.group_id).all()]
        targets += [uid for (uid,) in db.query(models.User.id).filter(models.User.is_super_admin.is_(True)).all()]
        targets.append(message.sender_id)
        data = {"group_id": message.group_id, "message": _group_msg_out(message, _quotes(db, models.GroupMessage, [message])).model_dump(mode="json")}
    broker.publish_from_sync({"type": "chat_updated" if scope == "direct" else "group_updated", "target_user_ids": list(set(targets)), **data})


def _action_message(db: Session, scope: str, message_id: int, me: models.User):
    if scope not in ("direct", "group"):
        raise HTTPException(404, "Message not found")
    model = models.ChatMessage if scope == "direct" else models.GroupMessage
    message = db.query(model).filter(model.id == message_id).with_for_update().first()
    if message is None:
        raise HTTPException(404, "Message not found")
    if scope == "direct":
        _get_my_conversation(db, message.conversation_id, me)
    else:
        _require_group_member(db, message.group_id, me)
    return message


@router.patch("/messages/{scope}/{message_id}")
def edit_message(scope: str, message_id: int, payload: schemas.ChatEdit, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    message = _action_message(db, scope, message_id, me)
    if message.sender_id != me.id:
        raise HTTPException(403, "শুধু নিজের বার্তা সম্পাদনা করা যায়")
    if message.deleted_at:
        raise HTTPException(409, "মুছে ফেলা বার্তা সম্পাদনা করা যায় না")
    if not payload.body.strip() and not message.attachment_url:
        raise HTTPException(400, "বার্তা খালি রাখা যাবে না")
    message.body = payload.body.strip()
    message.edited_at = bd_now()
    db.commit()
    _publish_message(db, message, scope)
    return _out(db, message, scope)


@router.delete("/messages/{scope}/{message_id}")
def delete_message(scope: str, message_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    message = _action_message(db, scope, message_id, me)
    if message.sender_id != me.id:
        raise HTTPException(403, "শুধু নিজের বার্তা মুছে ফেলা যায়")
    message.deleted_at = message.deleted_at or bd_now()
    message.body = ""
    message.reactions = {}
    message.pinned_at = message.pinned_by = None
    db.commit()
    _publish_message(db, message, scope)
    return _out(db, message, scope)


@router.put("/messages/{scope}/{message_id}/reaction")
def react_message(scope: str, message_id: int, payload: schemas.ChatReact, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    message = _action_message(db, scope, message_id, me)
    if message.deleted_at:
        raise HTTPException(409, "মুছে ফেলা বার্তায় reaction দেওয়া যায় না")
    if payload.emoji not in (None, "👍", "❤️", "😂", "😮", "😢", "🙏"):
        raise HTTPException(400, "Unsupported reaction")
    reactions = dict(message.reactions or {})
    if payload.emoji:
        reactions[me.id] = payload.emoji
    else:
        reactions.pop(me.id, None)
    message.reactions = reactions
    db.commit()
    _publish_message(db, message, scope)
    return _out(db, message, scope)


def _out(db: Session, message, scope: str):
    if scope == "direct":
        return _msg_out(message, _quotes(db, models.ChatMessage, [message]))
    return _group_msg_out(message, _quotes(db, models.GroupMessage, [message]))


@router.post("/messages/{scope}/{message_id}/pin")
def pin_message(scope: str, message_id: int, payload: schemas.ChatPinIn, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("chat.use"))):
    """Pin a message to the top of the chat (every member sees it), or unpin it."""
    message = _action_message(db, scope, message_id, me)
    if message.deleted_at:
        raise HTTPException(409, "মুছে ফেলা বার্তা পিন করা যায় না")
    message.pinned_at, message.pinned_by = (bd_now(), me.id) if payload.pinned else (None, None)
    db.commit()
    _publish_message(db, message, scope)
    return _out(db, message, scope)


@router.put("/pins")
def pin_chat(payload: schemas.ChatChatPin, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    """Keep a chat at the top of MY chat list (only for me)."""
    if payload.kind == "direct":
        _get_my_conversation(db, int(payload.ref_id) if payload.ref_id.isdigit() else -1, me)
    else:
        _require_group_member(db, payload.ref_id, me)
    row = db.query(models.ChatPin).filter_by(user_id=me.id, kind=payload.kind, ref_id=payload.ref_id).first()
    if payload.pinned and row is None:
        if db.query(models.ChatPin.id).filter_by(user_id=me.id).count() >= 10:
            raise HTTPException(400, "সর্বোচ্চ ১০টি চ্যাট পিন করা যায়")
        db.add(models.ChatPin(user_id=me.id, kind=payload.kind, ref_id=payload.ref_id))
    elif not payload.pinned and row is not None:
        db.delete(row)
    db.commit()
    return {"ok": True, "pinned": payload.pinned}


@router.post("/messages/{scope}/{message_id}/forward")
def forward_message(scope: str, message_id: int, payload: schemas.ChatForward, request: Request,
                    db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    """Send a copy of a message (text and files) to other chats; each copy is marked "ফরোয়ার্ড করা"."""
    rate_limiter.check(request, scope=f"chat:{me.id}", limit=60, window_seconds=60)
    source = _action_message(db, scope, message_id, me)
    if source.deleted_at:
        raise HTTPException(409, "মুছে ফেলা বার্তা ফরোয়ার্ড করা যায় না")
    items = _stored_attachments(source)
    body = source.body or ""
    columns = _attachment_columns(items)
    conversations: list[models.ChatConversation] = [_get_my_conversation(db, cid, me) for cid in dict.fromkeys(payload.conversation_ids)]
    for user_id in dict.fromkeys(payload.user_ids):
        if user_id == me.id:
            continue
        peer = db.query(models.User).filter(models.User.id == user_id, models.User.is_active.is_(True)).first()
        if peer is None:
            continue
        a, b = _pair(me.id, peer.id)
        conv = db.query(models.ChatConversation).filter_by(user_a_id=a, user_b_id=b).first()
        if conv is None:
            conv = models.ChatConversation(user_a_id=a, user_b_id=b)
            db.add(conv)
            db.flush()
        if all(c.id != conv.id for c in conversations):
            conversations.append(conv)
    group_ids = list(dict.fromkeys(payload.group_ids))
    for group_id in group_ids:
        _require_group_member(db, group_id, me)
    if not conversations and not group_ids:
        raise HTTPException(400, "কোথায় ফরোয়ার্ড করবেন বাছুন")
    preview = _attachment_preview(body, items)
    direct_events, group_events = [], []
    for conv in conversations:
        copy = models.ChatMessage(conversation_id=conv.id, sender_id=me.id, body=body, forwarded=True, **columns)
        db.add(copy)
        conv.last_message_at = bd_now()
        _notify_recipient(db, conv, me, preview)
        direct_events.append((conv, copy))
    from .. import web_push
    for group_id in group_ids:
        copy = models.GroupMessage(group_id=group_id, sender_id=me.id, body=body, forwarded=True, **columns)
        db.add(copy)
        db.flush()
        member_ids = [uid for (uid,) in db.query(models.GroupMember.user_id).filter_by(group_id=group_id).all() if uid != me.id]
        group = db.get(models.Group, group_id)
        copy.receipts = {uid: {} for uid in member_ids}
        text = f"{me.name} — {group.name if group else 'Group'}: ↪ {preview[:60]}"
        for uid in member_ids:
            db.add(models.Notification(user_id=uid, message=text, type="group_message",
                                       target_url=f"/admin/chat?g={group_id}", actor_id=me.id))
            web_push.queue(db, uid, text, f"/admin/chat?g={group_id}", "group_message")
        group_events.append((group_id, member_ids, copy))
    db.commit()
    for conv, copy in direct_events:
        db.refresh(copy)
        broker.publish_from_sync({"type": "chat_message", "target_user_ids": [conv.user_a_id, conv.user_b_id],
                                  "conversation_id": conv.id, "message": _msg_out(copy).model_dump(mode="json")})
    for group_id, member_ids, copy in group_events:
        db.refresh(copy)
        broker.publish_from_sync({"type": "group_message", "target_user_ids": member_ids + [me.id], "group_id": group_id,
                                  "message": _group_msg_out(copy).model_dump(mode="json")})
    return {"ok": True, "sent": len(direct_events) + len(group_events)}


@router.get("/messages/{scope}/{message_id}/download")
def download_attachment(scope: str, message_id: int, index: int = 0, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    message = _action_message(db, scope, message_id, me)
    items = _stored_attachments(message)
    item = items[index] if 0 <= index < len(items) else None
    path = _attachment_path(item["url"]) if item else None
    if message.deleted_at or not path or not upload_exists(path):
        raise HTTPException(404, "ফাইল পাওয়া যায়নি")
    name = os.path.basename((item.get("name") or os.path.basename(path)).replace("\\", "/"))
    real_ext = os.path.splitext(path)[1].lower()
    if real_ext and not name.lower().endswith(real_ext) and not (real_ext == ".jpg" and name.lower().endswith(".jpeg")):
        name += real_ext  # the file keeps its real format / extension
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if not os.path.isfile(path):  # stored gzipped by Settings → ডেটা কমপ্রেশন: the same bytes come back
        from urllib.parse import quote

        from fastapi.responses import Response

        headers["Content-Disposition"] = f"attachment; filename*=utf-8''{quote(name)}"
        return Response(read_upload(path), media_type="application/octet-stream", headers=headers)
    return FileResponse(path, filename=name, media_type="application/octet-stream", headers=headers)


@router.post("/received")
def acknowledge_received(payload: schemas.ChatReceipt, db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    # The receiver's authenticated app acknowledges receipt; presence alone does not.
    direct = db.query(models.ChatMessage).join(models.ChatConversation).filter(
        or_(models.ChatConversation.user_a_id == me.id, models.ChatConversation.user_b_id == me.id),
        models.ChatMessage.sender_id != me.id, models.ChatMessage.delivered_at.is_(None))
    groups = db.query(models.GroupMessage).filter(models.GroupMessage.group_id.in_(_my_active_group_ids(db, me)), models.GroupMessage.sender_id != me.id)
    direct = direct.filter(models.ChatMessage.id.in_(payload.direct_ids))
    groups = groups.filter(models.GroupMessage.id.in_(payload.group_ids))
    changed = []
    for message in direct.with_for_update(of=models.ChatMessage).limit(1000).all():
        message.delivered_at = bd_now()
        changed.append((message, "direct"))
    for message in groups.with_for_update().all():
        receipts = dict(message.receipts or {})
        if me.id in receipts and not receipts[me.id].get("delivered_at"):
            receipts[me.id] = {**receipts[me.id], "delivered_at": bd_now().isoformat()}
            message.receipts = receipts
            changed.append((message, "group"))
    db.commit()
    for message, scope in changed:
        _publish_message(db, message, scope)
    return {"ok": True, "updated": len(changed)}


@router.get("/pending-delivery")
def pending_delivery(db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    direct = db.query(models.ChatMessage).join(models.ChatConversation).filter(
        or_(models.ChatConversation.user_a_id == me.id, models.ChatConversation.user_b_id == me.id),
        models.ChatMessage.sender_id != me.id, models.ChatMessage.delivered_at.is_(None),
    ).order_by(models.ChatMessage.id).limit(100).all()
    groups = db.query(models.GroupMessage).filter(
        models.GroupMessage.group_id.in_(_my_active_group_ids(db, me)),
        models.GroupMessage.sender_id != me.id,
    ).order_by(models.GroupMessage.id).all()
    waiting = [message for message in groups if me.id in (message.receipts or {}) and not message.receipts[me.id].get("delivered_at")][:100]
    return {"direct": [_msg_out(m) for m in direct], "group": [_group_msg_out(m) for m in waiting]}


def _broadcast_msg_out(m: models.BroadcastMessage) -> schemas.BroadcastMessageOut:
    return schemas.BroadcastMessageOut(
        id=m.id,
        sender_id=m.sender_id,
        sender_name=m.sender.name if m.sender else "",
        sender_image_url=(m.sender.profile_image_url if m.sender else "") or "",
        body=m.body,
        kind=m.kind or "text",
        attachment_url=m.attachment_url,
        attachment_name=m.attachment_name,
        attachment_size=m.attachment_size,
        attachment_mime=m.attachment_mime,
        created_at=m.created_at,
    )


@router.get("/broadcast", response_model=list[schemas.BroadcastMessageOut])
def list_broadcast_messages(
    before_id: Optional[int] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.use")),
):
    query = db.query(models.BroadcastMessage)
    if before_id:
        query = query.filter(models.BroadcastMessage.id < before_id)
    rows = query.order_by(models.BroadcastMessage.id.desc()).limit(max(1, min(limit, 100))).all()
    return [_broadcast_msg_out(m) for m in reversed(rows)]


@router.post("/broadcast", response_model=schemas.BroadcastMessageOut)
def send_broadcast_message(
    payload: schemas.ChatSend,
    request: Request,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.broadcast")),
):
    rate_limiter.check(request, scope=f"broadcast:{me.id}", limit=20, window_seconds=300)
    body = payload.body.strip()
    if not body and not payload.attachment_url:
        raise HTTPException(status_code=400, detail="মেসেজ খালি রাখা যাবে না")
    message = models.BroadcastMessage(
        sender_id=me.id,
        body=body,
        kind=payload.kind if payload.attachment_url else "text",
        attachment_url=_checked_attachment(payload.attachment_url),
        attachment_name=payload.attachment_name,
        attachment_size=payload.attachment_size,
        attachment_mime=payload.attachment_mime,
    )
    db.add(message)
    db.flush()

    recipients = [u.id for u in db.query(models.User.id).filter(models.User.is_active.is_(True), models.User.id != me.id).all()]
    for uid in recipients:
        db.add(
            models.Notification(
                user_id=uid,
                message=f"📢 {me.name}: {(body or 'Attachment')[:60]}",
                type="broadcast_message",
                target_url=f"/admin/notices?notice_id={message.id}",
                actor_id=me.id,
            )
        )
        from .. import web_push
        web_push.queue(db, uid, f"📢 {me.name}: {(body or 'Attachment')[:60]}", f"/admin/notices?notice_id={message.id}",
                       "broadcast_message")
    db.commit()
    db.refresh(message)
    out = _broadcast_msg_out(message)
    broker.publish_from_sync(
        {
            "type": "broadcast_message",
            "target_user_ids": recipients + [me.id],
            "message": out.model_dump(mode="json"),
        }
    )
    return out


@router.put("/broadcast/{message_id}", response_model=schemas.BroadcastMessageOut)
def update_broadcast_message(
    message_id: int,
    payload: schemas.ChatSend,
    request: Request,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.broadcast")),
):
    message = db.query(models.BroadcastMessage).filter(models.BroadcastMessage.id == message_id).first()
    if message is None:
        raise HTTPException(status_code=404, detail="নোটিশ পাওয়া যায়নি")
    body = payload.body.strip()
    checked_attachment = _checked_attachment(payload.attachment_url) if payload.attachment_url else None
    if not body and not checked_attachment:
        raise HTTPException(status_code=400, detail="মেসেজ খালি রাখা যাবে না")

    rate_limiter.check(request, scope=f"broadcast:{me.id}", limit=20, window_seconds=300)
    message.body = body
    message.kind = payload.kind if checked_attachment else "text"
    message.attachment_url = checked_attachment
    message.attachment_name = payload.attachment_name if checked_attachment else None
    message.attachment_size = payload.attachment_size if checked_attachment else None
    message.attachment_mime = payload.attachment_mime if checked_attachment else None
    target_url = f"/admin/notices?notice_id={message.id}"
    db.query(models.Notification).filter(
        models.Notification.type == "broadcast_message",
        models.Notification.target_url == target_url,
    ).update({"message": f"📢 {message.sender.name if message.sender else me.name}: {(body or 'Attachment')[:60]}"}, synchronize_session=False)
    db.commit()
    db.refresh(message)
    out = _broadcast_msg_out(message)
    recipients = [u.id for u in db.query(models.User.id).filter(models.User.is_active.is_(True)).all()]
    broker.publish_from_sync({
        "type": "broadcast_message",
        "target_user_ids": recipients,
        "message": out.model_dump(mode="json"),
    })
    return out


@router.delete("/broadcast/{message_id}")
def delete_broadcast_message(
    message_id: int,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("chat.broadcast")),
):
    message = db.query(models.BroadcastMessage).filter(models.BroadcastMessage.id == message_id).first()
    if message is None:
        raise HTTPException(status_code=404, detail="নোটিশ পাওয়া যায়নি")
    if message.attachment_url:
        path = _attachment_path(message.attachment_url)
        if path:
            remove_upload(path)
    target_url = f"/admin/notices?notice_id={message.id}"
    legacy_message = f"📢 {message.sender.name if message.sender else 'Admin'}: {(message.body or 'Attachment')[:60]}"
    db.query(models.Notification).filter(
        models.Notification.type == "broadcast_message",
        or_(
            models.Notification.target_url == target_url,
            and_(models.Notification.target_url == "/admin/notices", models.Notification.message == legacy_message),
        ),
    ).delete(synchronize_session=False)
    db.delete(message)
    db.commit()
    return {"ok": True}


@router.post("/broadcast/read")
def mark_broadcast_read(db: Session = Depends(get_db), me: models.User = Depends(require_perm("chat.use"))):
    last = db.query(models.BroadcastMessage.id).order_by(models.BroadcastMessage.id.desc()).first()
    row = db.query(models.BroadcastMessageRead).filter(models.BroadcastMessageRead.user_id == me.id).first()
    if row is None:
        row = models.BroadcastMessageRead(user_id=me.id, last_read_message_id=0)
        db.add(row)
        db.flush()
    if last:
        row.last_read_message_id = max(row.last_read_message_id, last[0])
    db.commit()
    return {"ok": True}
