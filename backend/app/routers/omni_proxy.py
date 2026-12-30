"""AI এজেন্ট section: the Omni Agent pages inside this app.

The browser only talks to this app (its own login). This router forwards /api/omni/<path> to the Omni Agent backend
with one Omni login (set in AI এজেন্ট → সংযোগ ও সেটআপ) plus the main-app user's role in `X-Acting-Role`, which Omni
uses to LOWER that login's rights (never raise them) — so every Omni route keeps its own role check.

Role from this app's permissions:  Super Admin / admin → owner · social.manage → admin · social.reply → agent ·
social.view → viewer · otherwise no access.
An Omni-side 401 (login expired / wrong) is retried once and never passed on as 401 (that would log the user out here).
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from .. import models, omni_bridge
from ..auth import get_current_user
from ..database import get_db
from ..permissions import has_perm

router = APIRouter(prefix="/api/omni", tags=["omni-agent"])
LEVEL = {"viewer": 1, "agent": 2, "senior": 3, "admin": 4, "owner": 5}
_PATH = re.compile(r"^(api/v1/[\w\-./]*|health(/[\w\-]*)?)$")
_PASS_HEADERS = ("content-type", "content-disposition", "cache-control")


def omni_role(db: Session, me: models.User) -> Optional[str]:
    if getattr(me, "is_super_admin", False) or me.role == "admin":
        return "owner"
    if has_perm(db, me, "social.manage"):
        return "admin"
    if has_perm(db, me, "social.reply"):
        return "agent"
    if has_perm(db, me, "social.view"):
        return "viewer"
    return None


def _role_or_403(db: Session, me: models.User) -> str:
    role = omni_role(db, me)
    if role is None:
        raise HTTPException(status_code=403, detail="AI এজেন্ট দেখতে সোশ্যাল ইনবক্সের অনুমতি লাগবে")
    return role


@router.get("/me")
def me_info(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    role = _role_or_403(db, me)
    cfg = omni_bridge.load_config(db)
    url, email, password = omni_bridge.service_config(db)
    return {"role": role, "configured": bool(url and email and password), "omni_url": cfg["omni_url"],
            "can_setup": has_perm(db, me, "social.manage") or role == "owner",
            "user": {"id": me.id, "full_name": me.name, "email": me.email, "role": role}}


@router.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(path: str, request: Request, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    role = _role_or_403(db, me)
    if not _PATH.match(path) or ".." in path:
        raise HTTPException(status_code=404, detail="Not found")
    if path.startswith("api/v1/auth/") and not (request.method == "GET" and path == "api/v1/auth/me"):
        raise HTTPException(status_code=403, detail="Omni লগইন এখান থেকে বদলানো যায় না")
    url, email, password = omni_bridge.service_config(db)
    db.close()  # the forwarded call can be slow (AI); do not hold a DB connection meanwhile
    body = await request.body()
    headers = {"X-Acting-Role": role, "X-Acting-User": quote(me.name or me.username or "", safe=""),
               "Accept": request.headers.get("accept", "application/json")}
    if request.headers.get("content-type"):
        headers["Content-Type"] = request.headers["content-type"]
    params = list(request.query_params.multi_items())
    try:
        for attempt in (1, 2):
            token = await omni_bridge.service_token(url, email, password, force=attempt == 2)
            try:
                async with httpx.AsyncClient(timeout=180) as client:
                    r = await client.request(request.method, f"{url}/{path}", params=params, content=body,
                                             headers={**headers, "Authorization": f"Bearer {token}"})
            except httpx.HTTPError as exc:
                raise omni_bridge.OmniUnavailable(f"Omni Agent-এ সংযোগ হচ্ছে না ({type(exc).__name__}) — Omni চালু আছে তো?") from exc
            if r.status_code != 401:
                break
        else:
            raise omni_bridge.OmniUnavailable("Omni Agent-এ লগইন হয়নি — AI এজেন্ট → সংযোগ ও সেটআপ-এ ইমেইল / পাসওয়ার্ড ঠিক করুন")
    except omni_bridge.OmniUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    out = {k: v for k, v in r.headers.items() if k.lower() in _PASS_HEADERS}
    return Response(content=r.content, status_code=r.status_code, headers=out)
