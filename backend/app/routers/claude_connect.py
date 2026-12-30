"""Settings → Claude AI: each account manages its own Claude connections."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import claude_mcp, models, permissions
from ..agent import widget_agent
from ..auth import get_current_user
from ..database import get_db
from ..models import bd_now

router = APIRouter(prefix="/api/claude", tags=["claude"])


def _require(db: Session, user: models.User) -> None:
    if not permissions.has_perm(db, user, claude_mcp.PERMISSION):
        raise HTTPException(status_code=403, detail="আপনার অ্যাকাউন্টের Claude সংযোগ করার অনুমতি নেই — এডমিনকে বলুন")


class ConnectionIn(BaseModel):
    name: str = Field(default="Claude Desktop", min_length=1, max_length=80)
    can_write: bool = False


def _out(c: models.ClaudeConnection) -> dict:
    return {
        "id": c.id, "name": c.name, "can_write": bool(c.can_write), "token_hint": c.token_hint,
        "created_at": c.created_at, "last_used_at": c.last_used_at, "request_count": c.request_count or 0,
        "active": c.revoked_at is None,
        "connected": c.first_connected_at is not None,
        "first_connected_at": c.first_connected_at, "last_connected_at": c.last_connected_at,
        "client_name": c.client_name or "",
    }


@router.get("/status")
def status(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    allowed = permissions.has_perm(db, me, claude_mcp.PERMISSION)
    perms = permissions.get_effective_permissions(db, me)
    return {
        "allowed": allowed,
        "tools": [
            {"name": name, "changes": writes, "description": desc}
            for name, (writes, desc, _schema, _fn) in claude_mcp.TOOLS.items()
        ],
        "can_teach": bool(allowed and widget_agent.ai_may(db, me, "ai_chat.teach")),
        "can_assign": permissions.is_legacy_admin(me) or "tasks.assign" in perms,
        "can_edit_guests": permissions.is_legacy_admin(me) or "guests.manage" in perms,
    }


@router.get("/connections")
def list_connections(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    rows = (db.query(models.ClaudeConnection)
            .filter(models.ClaudeConnection.user_id == me.id, models.ClaudeConnection.revoked_at.is_(None))
            .order_by(models.ClaudeConnection.created_at.desc()).all())
    return [_out(c) for c in rows]


@router.post("/connections")
def create_connection(payload: ConnectionIn, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    """The token is shown ONCE — only its hash is stored."""
    _require(db, me)
    active = db.query(models.ClaudeConnection).filter(
        models.ClaudeConnection.user_id == me.id, models.ClaudeConnection.revoked_at.is_(None)).count()
    if active >= 5:
        raise HTTPException(status_code=400, detail="সর্বোচ্চ ৫টি সংযোগ রাখা যায় — পুরনো একটি বাতিল করুন")
    raw = claude_mcp.generate_token()
    conn = models.ClaudeConnection(user_id=me.id, name=payload.name.strip(), can_write=payload.can_write,
                                   token_hash=claude_mcp.hash_token(raw), token_hint=raw[-4:])
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return {**_out(conn), "token": raw}


@router.delete("/connections/{connection_id}")
def revoke_connection(connection_id: int, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    conn = db.query(models.ClaudeConnection).filter(
        models.ClaudeConnection.id == connection_id, models.ClaudeConnection.user_id == me.id).first()
    if conn is None:
        raise HTTPException(status_code=404, detail="সংযোগ পাওয়া যায়নি")
    conn.revoked_at = bd_now()
    db.commit()
    return {"ok": True}


@router.get("/activity")
def activity(all_users: bool = False, limit: int = 50, db: Session = Depends(get_db),
             me: models.User = Depends(get_current_user)):
    """What Claude changed. Own account; a Super Admin can see everyone's."""
    q = db.query(models.AgentAuditLog).filter(models.AgentAuditLog.tool_name.like("claude:%"))
    if not (all_users and me.is_super_admin):
        q = q.filter(models.AgentAuditLog.user_id == me.id)
    rows = q.order_by(models.AgentAuditLog.id.desc()).limit(max(1, min(limit, 200))).all()
    names = {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_({r.user_id for r in rows})).all()} if rows else {}
    return [{
        "id": r.id, "account": names.get(r.user_id, ""), "tool": (r.tool_name or "").removeprefix("claude:"),
        "input": {k: v for k, v in (r.input_params or {}).items() if not k.startswith("_")},
        "ok": (r.input_params or {}).get("_ok", True), "connection": (r.input_params or {}).get("_connection", ""),
        "result": r.result_summary, "at": r.created_at,
    } for r in rows]
