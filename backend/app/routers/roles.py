import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..database import get_db
from ..permissions import (
    AI_KEYS,
    ALL_PERMISSION_KEYS,
    BASELINE_ROLE_KEY,
    NON_ASSIGNABLE_ROLE_KEYS,
    PERMISSIONS,
    require_super_admin,
)

router = APIRouter(prefix="/api/roles", tags=["roles"])


def _member_counts(db: Session) -> dict[str, int]:
    rows = db.query(models.GroupMember.role_id, func.count(models.GroupMember.id)).group_by(models.GroupMember.role_id).all()
    return {role_id: int(total) for role_id, total in rows}


def _serialize(role: models.Role, counts: dict[str, int]) -> schemas.RoleOut:
    return schemas.RoleOut(
        id=role.id,
        key=role.key,
        name=role.name,
        description=role.description or "",
        is_system=bool(role.is_system),
        is_baseline=role.key == BASELINE_ROLE_KEY,
        assignable=role.key not in NON_ASSIGNABLE_ROLE_KEYS,
        member_count=counts.get(role.id, 0),
        permissions=sorted(p.permission for p in role.permissions),
    )


def _validate_permissions(perms: list[str]) -> set[str]:
    unknown = set(perms) - ALL_PERMISSION_KEYS
    if unknown:
        raise HTTPException(status_code=400, detail=f"অজানা অনুমতি: {', '.join(sorted(unknown))}")
    return set(perms)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "role"


def _get(db: Session, role_id: str) -> models.Role:
    role = db.query(models.Role).filter(models.Role.id == role_id).first()
    if role is None:
        raise HTTPException(status_code=404, detail="রোল পাওয়া যায়নি")
    return role


@router.get("/permissions", response_model=list[schemas.PermissionCatalogItem])
def permission_catalog(_user: models.User = Depends(get_current_user)):
    from ..permission_docs import doc_for
    from ..permissions import PROJECT_PERMISSION_KEYS, SUPER_GRANTABLE_EXTRAS, SUPER_ONLY_PERMISSIONS

    def extra(k: str) -> str:  # who may give it to one member as a group extra (Group → member)
        if k in SUPER_GRANTABLE_EXTRAS or k == "group.manage_members":
            return "super"
        return "never" if k in SUPER_ONLY_PERMISSIONS else "any"

    return [schemas.PermissionCatalogItem(key=k, label=label, category=cat, project_scoped=k in PROJECT_PERMISSION_KEYS,
                                          extra=extra(k), ai=k in AI_KEYS, **doc_for(k))
            for k, label, cat in PERMISSIONS]


# ── AI access per PERSON (user, 20 Dec 2026: "role wise and user wise ai chat agent er access daw") ──
class AiUserAccessIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=40)
    key: str = Field(min_length=1, max_length=60)
    value: Optional[bool] = None  # true = give, false = take away, null = as the role says


@router.get("/ai-user-access")
def ai_user_access(user_id: str = "", db: Session = Depends(get_db), _su: models.User = Depends(require_super_admin)):
    """Everyone with a personal AI rule (+ one person's effective AI access when user_id is given)."""
    from ..permissions import ai_user_overrides, get_effective_permissions

    overrides = ai_user_overrides(db)
    ids = set(overrides) | ({user_id} if user_id else set())
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(ids)).all()} if ids else {}
    out = {"overrides": [{"user_id": uid, "name": (users[uid].name if uid in users else "মুছে ফেলা ইউজার"),
                          "rules": rules} for uid, rules in overrides.items() if rules]}
    if user_id:
        person = users.get(user_id)
        if person is None:
            raise HTTPException(404, "ইউজার পাওয়া যায়নি")
        db.info.pop("qf_perm_memo", None)
        have = get_effective_permissions(db, person)
        rules = overrides.get(user_id, {})
        # what the role(s) give without this person's own rules
        db.info["qf_ai_user_access"] = {"v": {k: v for k, v in overrides.items() if k != user_id}}
        db.info.pop("qf_perm_memo", None)
        from_role = get_effective_permissions(db, person)
        db.info.pop("qf_ai_user_access", None)
        db.info.pop("qf_perm_memo", None)
        out["person"] = {"id": person.id, "name": person.name, "is_super_admin": bool(person.is_super_admin),
                         "access": {k: k in have for k in sorted(AI_KEYS)},
                         "from_role": {k: k in from_role for k in sorted(AI_KEYS)}, "rules": rules}
    return out


@router.put("/ai-user-access")
def set_ai_user_access(payload: AiUserAccessIn, db: Session = Depends(get_db),
                       _su: models.User = Depends(require_super_admin)):
    import json

    from ..permissions import AI_USER_ACCESS, ai_user_overrides

    if payload.key not in AI_KEYS:
        raise HTTPException(400, "এটি AI অ্যাক্সেসের তালিকায় নেই")
    if db.get(models.User, payload.user_id) is None:
        raise HTTPException(404, "ইউজার পাওয়া যায়নি")
    data = {k: dict(v) for k, v in ai_user_overrides(db).items()}
    rules = data.setdefault(payload.user_id, {})
    if payload.value is None:
        rules.pop(payload.key, None)
    else:
        rules[payload.key] = bool(payload.value)
    data = {k: v for k, v in data.items() if v}
    row = db.query(models.AppSetting).filter(models.AppSetting.key == AI_USER_ACCESS).first()
    if row is None:
        row = models.AppSetting(key=AI_USER_ACCESS, label="AI access per person", category="internal", is_secret=False, value="")
        db.add(row)
    row.value = json.dumps(data, ensure_ascii=False)
    db.commit()
    db.info.pop("qf_ai_user_access", None)
    db.info.pop("qf_perm_memo", None)
    return {"ok": True, "rules": data.get(payload.user_id, {})}


@router.get("", response_model=list[schemas.RoleOut])
def list_roles(db: Session = Depends(get_db), _user: models.User = Depends(get_current_user)):
    counts = _member_counts(db)
    roles = db.query(models.Role).order_by(models.Role.name).all()
    # baseline first, then the rest alphabetically; Super Admin last
    roles.sort(key=lambda r: (r.key != BASELINE_ROLE_KEY, r.key == "super_admin", (r.name or "").lower()))
    return [_serialize(r, counts) for r in roles]


@router.post("", response_model=schemas.RoleOut)
def create_role(payload: schemas.RoleIn, db: Session = Depends(get_db), _su: models.User = Depends(require_super_admin)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="রোলের নাম দিন")
    if db.query(models.Role).filter(func.lower(models.Role.name) == name.lower()).first():
        raise HTTPException(status_code=400, detail="এই নামে রোল আগে থেকেই আছে")
    perms = _validate_permissions(payload.permissions)
    base = _slug(name)
    key, n = base, 2
    while db.query(models.Role).filter(models.Role.key == key).first():
        key, n = f"{base}_{n}", n + 1
    role = models.Role(key=key, name=name, description=payload.description.strip(), is_system=False)
    db.add(role)
    db.flush()
    for perm in sorted(perms):
        db.add(models.RolePermission(role_id=role.id, permission=perm))
    db.commit()
    db.refresh(role)
    return _serialize(role, {})


@router.put("/{role_id}", response_model=schemas.RoleOut)
def update_role(
    role_id: str,
    payload: schemas.RoleIn,
    db: Session = Depends(get_db),
    _su: models.User = Depends(require_super_admin),
):
    """Edit name / description / permissions. Called on every checkbox click (auto-save)."""
    role = _get(db, role_id)
    if role.key == "super_admin":
        raise HTTPException(status_code=400, detail="সুপার এডমিন রোল পরিবর্তন করা যাবে না")
    perms = _validate_permissions(payload.permissions)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="রোলের নাম দিন")
    if role.key != BASELINE_ROLE_KEY:  # the baseline keeps its name
        clash = db.query(models.Role).filter(func.lower(models.Role.name) == name.lower(), models.Role.id != role.id).first()
        if clash:
            raise HTTPException(status_code=400, detail="এই নামে রোল আগে থেকেই আছে")
        role.name = name
    role.description = payload.description.strip()
    current = {p.permission: p for p in role.permissions}
    for perm, row in current.items():
        if perm not in perms:
            role.permissions.remove(row)
    for perm in sorted(perms - set(current)):
        role.permissions.append(models.RolePermission(permission=perm))
    db.commit()
    db.refresh(role)
    return _serialize(role, _member_counts(db))


@router.delete("/{role_id}")
def delete_role(role_id: str, db: Session = Depends(get_db), _su: models.User = Depends(require_super_admin)):
    role = _get(db, role_id)
    if role.key in NON_ASSIGNABLE_ROLE_KEYS:
        raise HTTPException(status_code=400, detail="এই রোল মুছে ফেলা যাবে না")
    in_use = db.query(models.GroupMember).filter(models.GroupMember.role_id == role.id).count()
    if in_use:
        raise HTTPException(status_code=409, detail=f"এই রোল এখনো {in_use} জন সদস্যের আছে। আগে তাদের রোল বদলান বা গ্রুপ থেকে সরান।")
    db.delete(role)
    db.commit()
    return {"ok": True}
