"""Social Inbox conversation labels (like Meta Business Suite's labels): team-wide names such as "প্রোগ্রাম আগ্রহী"
or "পরে কল" that staff put on a conversation, then filter the inbox list by.

Labels live in this software only (Meta's own label API is not used: its labels are per Page and would not cover
WhatsApp). Who may do what:
  * see / put on / take off: whoever may open the conversation (social.view + social_access.check_contact)
  * create / rename / recolour / delete a label: social.manage
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from . import models

COLORS = ("blue", "green", "orange", "red", "purple", "pink", "teal", "gray")
MAX_LABELS = 60  # labels in the whole team list
MAX_PER_CONTACT = 10


def clean_name(name: str) -> str:
    return " ".join(str(name or "").split())[:60]


def clean_color(color: str) -> str:
    return color if color in COLORS else "blue"


def out(label: models.SocialLabel, used: int = 0) -> dict[str, Any]:
    return {"id": label.id, "name": label.name, "color": label.color or "blue", "used": used}


def all_labels(db: Session) -> list[models.SocialLabel]:
    return db.query(models.SocialLabel).order_by(models.SocialLabel.name).all()


def labels_for(db: Session, contact_ids: Iterable[int]) -> dict[int, list[dict[str, Any]]]:
    """contact id -> its labels ({id, name, color}), in label-name order."""
    ids = list(contact_ids)
    if not ids:
        return {}
    rows = (db.query(models.SocialContactLabel.contact_id, models.SocialLabel)
            .join(models.SocialLabel, models.SocialLabel.id == models.SocialContactLabel.label_id)
            .filter(models.SocialContactLabel.contact_id.in_(ids))
            .order_by(models.SocialLabel.name).all())
    result: dict[int, list[dict[str, Any]]] = {}
    for contact_id, label in rows:
        result.setdefault(contact_id, []).append({"id": label.id, "name": label.name, "color": label.color or "blue"})
    return result


def set_for_contact(db: Session, contact: models.SocialContact, label_ids: list[int], user_id: Optional[str]) -> list[dict[str, Any]]:
    """Replace the conversation's labels with `label_ids` (unknown ids are ignored). The caller commits."""
    wanted = {int(i) for i in label_ids if str(i).isdigit()}
    known = {row.id for row in db.query(models.SocialLabel.id).filter(models.SocialLabel.id.in_(wanted or {0}))}
    wanted = set(sorted(wanted & known)[:MAX_PER_CONTACT])
    current = {row.label_id: row for row in
               db.query(models.SocialContactLabel).filter(models.SocialContactLabel.contact_id == contact.id)}
    for label_id, row in current.items():
        if label_id not in wanted:
            db.delete(row)
    for label_id in wanted - set(current):
        db.add(models.SocialContactLabel(contact_id=contact.id, label_id=label_id, added_by=user_id))
    db.flush()
    return labels_for(db, [contact.id]).get(contact.id, [])


def delete_label(db: Session, label: models.SocialLabel) -> None:
    """The label and every place it is used (the conversations themselves stay)."""
    db.query(models.SocialContactLabel).filter(models.SocialContactLabel.label_id == label.id).delete(synchronize_session=False)
    db.delete(label)
