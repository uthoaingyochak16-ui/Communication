"""Family links between guest profiles ("কার সাথে কার কী সম্পর্ক").

A link is saved in both directions: (A, B, "বাবা") = B is A's father, and
(B, A, "সন্তান") = A is B's child. The other side's relation is guessed from
RELATIONS and can be changed on that profile.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from . import models, permissions

# relation → the relation seen from the other profile
RELATIONS: dict[str, str] = {
    "বাবা": "সন্তান", "মা": "সন্তান",
    "ছেলে": "বাবা/মা", "মেয়ে": "বাবা/মা", "সন্তান": "বাবা/মা", "বাবা/মা": "সন্তান",
    "স্বামী": "স্ত্রী", "স্ত্রী": "স্বামী",
    "ভাই": "ভাই/বোন", "বোন": "ভাই/বোন", "ভাই/বোন": "ভাই/বোন",
    "দাদা": "নাতি/নাতনি", "দাদি": "নাতি/নাতনি", "নানা": "নাতি/নাতনি", "নানি": "নাতি/নাতনি",
    "নাতি": "দাদা-দাদি/নানা-নানি", "নাতনি": "দাদা-দাদি/নানা-নানি", "নাতি/নাতনি": "দাদা-দাদি/নানা-নানি",
    "চাচা": "ভাতিজা/ভাতিজি", "চাচি": "ভাতিজা/ভাতিজি", "ফুপু": "ভাতিজা/ভাতিজি",
    "মামা": "ভাগ্নে/ভাগ্নি", "মামি": "ভাগ্নে/ভাগ্নি", "খালা": "ভাগ্নে/ভাগ্নি",
    "শ্বশুর": "জামাই/বউমা", "শাশুড়ি": "জামাই/বউমা",
    "জামাই": "শ্বশুর/শাশুড়ি", "বউমা": "শ্বশুর/শাশুড়ি",
    "পরিবারের সদস্য": "পরিবারের সদস্য",
}
DEFAULT = "পরিবারের সদস্য"


def inverse(relation: str) -> str:
    return RELATIONS.get((relation or "").strip(), DEFAULT)


def _upsert(db: Session, a: str, b: str, relation: str, by: Optional[str]) -> None:
    row = db.query(models.CustomerFamilyLink).filter_by(customer_id=a, related_id=b).first()
    if row is None:
        db.add(models.CustomerFamilyLink(customer_id=a, related_id=b, relation=relation, created_by=by))
    else:
        row.relation = relation


def link(db: Session, customer_id: str, related_id: str, relation: str,
         reverse: Optional[str] = None, by: Optional[str] = None) -> None:
    """related_id is customer_id's `relation`; the other side gets `reverse`
    (or the guessed inverse when it has no link back yet)."""
    relation = (relation or "").strip()[:60] or DEFAULT
    if not customer_id or not related_id or customer_id == related_id:
        raise ValueError("নিজের প্রোফাইলকে নিজের পরিবারের সদস্য করা যাবে না")
    _upsert(db, customer_id, related_id, relation, by)
    back = (reverse or "").strip()[:60]
    existing = db.query(models.CustomerFamilyLink).filter_by(customer_id=related_id, related_id=customer_id).first()
    if back or existing is None:
        _upsert(db, related_id, customer_id, back or inverse(relation), by)
    db.flush()


def unlink(db: Session, customer_id: str, related_id: str) -> None:
    link_table = models.CustomerFamilyLink
    db.query(link_table).filter(
        ((link_table.customer_id == customer_id) & (link_table.related_id == related_id))
        | ((link_table.customer_id == related_id) & (link_table.related_id == customer_id))
    ).delete(synchronize_session=False)


def family_of(db: Session, customer: models.Customer, viewer: Optional[models.User]) -> list[dict]:
    """The guest's family members (a profile the viewer may not open shows no details)."""
    rows = (
        db.query(models.CustomerFamilyLink, models.Customer)
        .join(models.Customer, models.Customer.id == models.CustomerFamilyLink.related_id)
        .filter(models.CustomerFamilyLink.customer_id == customer.id)
        .order_by(models.CustomerFamilyLink.created_at, models.CustomerFamilyLink.id)
        .all()
    )
    out = []
    for link_row, other in rows:
        visible = viewer is None or permissions.customer_visible(db, viewer, other.id)
        out.append({
            "related_id": other.id,
            "relation": link_row.relation or DEFAULT,
            "visible": visible,
            "full_name": other.full_name if visible else "অন্য গ্রুপের অতিথি",
            "mobile": other.mobile if visible else "",
            "profile_image_url": (other.profile_image_url or "") if visible else "",
        })
    return out


def move_links(db: Session, other_id: str, target_id: str) -> None:
    """Profile merge: the removed profile's family links move to the kept one."""
    link_table = models.CustomerFamilyLink
    rows = db.query(link_table).filter((link_table.customer_id == other_id) | (link_table.related_id == other_id)).all()
    moved = [((target_id if r.customer_id == other_id else r.customer_id),
              (target_id if r.related_id == other_id else r.related_id), r.relation, r.created_by) for r in rows]
    for r in rows:
        db.delete(r)
    db.flush()
    for a, b, relation, by in moved:
        if a != b and db.query(link_table.id).filter_by(customer_id=a, related_id=b).first() is None:
            db.add(link_table(customer_id=a, related_id=b, relation=relation, created_by=by))
            db.flush()
