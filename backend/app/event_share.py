"""Signed event-share attribution carried by public registration links."""
from __future__ import annotations

import jwt

from .config import settings


def sign(project_id: str, suppress_lead_task: bool, user_id: str | None = None) -> str:
    claims = {"purpose": "event_share", "project_id": project_id, "suppress_lead_task": bool(suppress_lead_task)}
    if user_id:
        claims["by"] = user_id  # whose link it is: "who added how many" on the program list
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def _decode(token: str, project_id: str) -> dict | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("purpose") != "event_share" or payload.get("project_id") != project_id:
        return None
    return payload


def shared_by(token: str, project_id: str) -> str | None:
    """The staff member whose share link was used (None = public / old link)."""
    payload = _decode(token, project_id)
    by = payload.get("by") if payload else None
    return str(by) if by else None


def suppresses_lead(token: str, project_id: str) -> bool:
    if not token:
        return False
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return False
    return bool(
        payload.get("purpose") == "event_share"
        and payload.get("project_id") == project_id
        and payload.get("suppress_lead_task") is True
    )
