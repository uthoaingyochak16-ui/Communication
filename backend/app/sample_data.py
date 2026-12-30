"""Demo data for trying everything in the AI এজেন্ট / নলেজ বেস / Social Inbox areas — and removing it again.

Everything made here is marked so it can be found and deleted without touching real data:
* knowledge Q&A: category "ডেমো · …" (and tag "ডেমো"); sheets: slug "demo-…"; variables: key "demo_…"
* Social Inbox (conversations, guests, leads, comments, posts): social_demo.py (external ids "demo-…")
Programs are not made: a published program is public on the registration site.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from . import models, social_demo
from .models import bd_now

TAG = "ডেমো"

QA = [  # (question / other wordings, answer, category, data class)
    ("কোয়ান্টাম মেথড কী? / quantum method ki", "কোয়ান্টাম মেথড হলো মেডিটেশনভিত্তিক জীবনযাপনের একটি বিজ্ঞান। নিয়মিত মেডিটেশন ও সঠিক জীবনদৃষ্টির মাধ্যমে শারীরিক, মানসিক, সামাজিক ও আত্মিক সুস্থতা অর্জনই এর লক্ষ্য।", "কোয়ান্টাম মেথড", "static"),
    ("মেডিটেশন কেন করব? / meditation er upokarita", "নিয়মিত মেডিটেশন মানসিক চাপ কমায়, মনোযোগ বাড়ায়, ঘুম ভালো করে এবং ইতিবাচক চিন্তায় সাহায্য করে। প্রতিদিন সকাল-সন্ধ্যা ৩০ মিনিট করে মেডিটেশন করার পরামর্শ দেওয়া হয়।", "কোয়ান্টাম মেথড", "static"),
    ("কোর্সে ভর্তি হতে কী লাগে? / admission process", "অনলাইনে রেজিস্ট্রেশন ফর্ম পূরণ করে ফি পরিশোধ করলেই ভর্তি নিশ্চিত হয়। ১৮ বছরের বেশি যে কেউ অংশ নিতে পারেন। রেজিস্ট্রেশনের পর আপনাকে SMS-এ নিশ্চিত করা হবে।", "ভর্তি", "slow"),
    ("কোর্সে কি সার্টিফিকেট দেওয়া হয়?", "হ্যাঁ, পুরো কোর্স শেষ করলে অংশগ্রহণের সনদ দেওয়া হয়।", "ভর্তি", "slow"),
    ("অনলাইনে কি কোর্স করা যায়? / online class ache", "কিছু কোর্স অনলাইনে Zoom-এর মাধ্যমে হয়। কোন ব্যাচ অনলাইন তা প্রোগ্রামের তালিকায় লেখা থাকে।", "ভর্তি", "slow"),
    ("ফি কি কিস্তিতে দেওয়া যায়?", "সাধারণত পুরো ফি একবারে দিতে হয়। বিশেষ প্রয়োজনে অফিসে যোগাযোগ করলে বিবেচনা করা হয়।", "ফি", "slow"),
    ("রক্তদান কীভাবে করব? / blood donate", "কোয়ান্টাম ল্যাবে সরাসরি এসে বা কোনো রক্তদান ক্যাম্পে রক্ত দিতে পারেন। ১৮–৬০ বছর বয়সী, ৫০ কেজির বেশি ওজনের সুস্থ মানুষ প্রতি ৪ মাসে একবার রক্ত দিতে পারেন।", "সেবা", "static"),
    ("আপনাদের অফিস কখন খোলা থাকে?", "অফিস প্রতিদিন সকাল ৯টা থেকে সন্ধ্যা ৭টা পর্যন্ত খোলা থাকে, শুক্রবার বন্ধ।", "যোগাযোগ", "slow"),
    ("শিশুদের জন্য কোনো কোর্স আছে?", "হ্যাঁ, ৮–১৫ বছর বয়সীদের জন্য আলাদা ‘কোয়ান্টাম কিডস’ কার্যক্রম আছে। বিস্তারিত জানতে ইনবক্সে মেসেজ করুন।", "কোর্স", "slow"),
    ("আজকে কয়টা আসন খালি আছে?", "এই মুহূর্তে {{demo_seats_left}}টি আসন খালি আছে।", "কোর্স", "slow"),
]

SHEETS = [
    ("demo-contacts", "যোগাযোগ নম্বর", "ফাউন্ডেশনের সব যোগাযোগ নম্বর: হটলাইন, শাখা, বিভাগ, কখন খোলা।",
     [("dept", "বিভাগ / শাখা", "text"), ("work", "কাজ", "text"), ("phone", "ফোন নম্বর", "phone"), ("hours", "খোলা থাকে", "text")],
     [("কেন্দ্রীয় হটলাইন", "সব তথ্য ও রেজিস্ট্রেশন", "09600-000000", "সকাল ৯টা – রাত ৯টা"),
      ("কাকরাইল অফিস", "কোর্স ও প্রোগ্রাম", "01700-000001", "সকাল ৯টা – সন্ধ্যা ৭টা"),
      ("কোয়ান্টাম ল্যাব", "রক্তদান ও রক্ত সংগ্রহ", "01700-000002", "২৪ ঘণ্টা"),
      ("চট্টগ্রাম সেন্টার", "চট্টগ্রামের প্রোগ্রাম", "01700-000003", "সকাল ১০টা – সন্ধ্যা ৬টা")]),
    ("demo-branches", "শাখা ও সেন্টার", "সব শাখা / সেন্টারের ঠিকানা ও যোগাযোগ।",
     [("name", "শাখার নাম", "text"), ("district", "জেলা", "text"), ("address", "ঠিকানা", "text"), ("phone", "ফোন", "phone")],
     [("কাকরাইল", "ঢাকা", "৩১/ভি শিল্পাচার্য জয়নুল আবেদীন সড়ক, কাকরাইল", "01700-000001"),
      ("উত্তরা", "ঢাকা", "সেক্টর ৭, উত্তরা", "01700-000004"),
      ("আগ্রাবাদ", "চট্টগ্রাম", "আগ্রাবাদ বাণিজ্যিক এলাকা", "01700-000003"),
      ("জিন্দাবাজার", "সিলেট", "জিন্দাবাজার, সিলেট", "01700-000005")]),
    ("demo-books", "বইয়ের তালিকা", "প্রকাশিত বই: নাম, লেখক, দাম, কোথায় পাওয়া যায়।",
     [("title", "বইয়ের নাম", "text"), ("author", "লেখক", "text"), ("price", "দাম", "money"), ("where", "কোথায় পাওয়া যায়", "text")],
     [("কোয়ান্টাম মেথড", "মহাজাতক", "৪০০ টাকা", "সব শাখা ও অনলাইন"),
      ("সাফল্যের চাবিকাঠি", "মহাজাতক", "২৫০ টাকা", "সব শাখা"),
      ("মেডিটেশন", "মহাজাতক", "২০০ টাকা", "সব শাখা ও অনলাইন"),
      ("আলোকিত জীবনের পথে", "মহাজাতক", "৩০০ টাকা", "কাকরাইল অফিস")]),
    ("demo-courses", "কোর্স ও ফি", "প্রতিটি কোর্সের সময়কাল, ফি ও কারা করতে পারেন।",
     [("course", "কোর্সের নাম", "text"), ("length", "সময়কাল", "text"), ("fee", "ফি", "money"), ("who", "কারা করতে পারেন", "text")],
     [("কোয়ান্টাম মেথড কোর্স", "৪ দিন", "৫০০০ টাকা", "১৮ বছরের বেশি যে কেউ"),
      ("জালালি কোর্স", "৪ দিন", "৪৫০০ টাকা", "কোয়ান্টাম কোর্স করা গ্র্যাজুয়েট"),
      ("প্রজ্ঞা জালালি", "২ দিন", "৩০০০ টাকা", "জালালি কোর্স করা গ্র্যাজুয়েট"),
      ("কোয়ান্টাম কিডস", "৩ দিন", "১৫০০ টাকা", "৮–১৫ বছর বয়সী শিশু")]),
]

VARIABLES = [  # key, label, value, type, unit, fresh hours
    ("demo_seats_left", "পরের ব্যাচে খালি আসন", "১২", "number", "টি", 24),
    ("demo_today_offer", "এই মাসের অফার", "গ্র্যাজুয়েটদের জন্য ১০% ছাড়", "text", "", 24 * 30),
    ("demo_hotline", "আজকের হটলাইন", "09600-000000", "text", "", 24 * 7),
]


def clear(db: Session) -> dict[str, Any]:
    qa = db.query(models.SocialQA).filter(models.SocialQA.category.like(f"{TAG} ·%")).delete(synchronize_session=False)
    sheet_ids = [s.id for s in db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug.like("demo-%")).all()]
    if sheet_ids:
        db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id.in_(sheet_ids)).delete(synchronize_session=False)
        db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.id.in_(sheet_ids)).delete(synchronize_session=False)
    variables = db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.key.like("demo\\_%", escape="\\")).delete(synchronize_session=False)
    db.commit()
    social = social_demo.clear(db)
    return {"qa": qa, "sheets": len(sheet_ids), "variables": variables, **social}


def seed(db: Session) -> dict[str, Any]:
    """Replaces any earlier demo data with a fresh set."""
    clear(db)
    now = bd_now()
    for question, answer, category, data_class in QA:
        db.add(models.SocialQA(question=question, answer=answer, category=f"{TAG} · {category}", data_class=data_class, tags=[TAG],
                               enabled=True, status="active", version=1, index_status="indexed",
                               review_due=(date.today() + timedelta(days=90)) if data_class == "slow" else None))
    for slug, name, description, columns, rows in SHEETS:
        sheet = models.KnowledgeSheet(slug=slug, name=f"{name} (ডেমো)", description=description, category="ডেমো",
                                      columns=[{"key": k, "label": label, "type": t, "required": i == 0, "options": []}
                                               for i, (k, label, t) in enumerate(columns)], enabled=True, review_days=30, reviewed_at=now)
        db.add(sheet)
        db.flush()
        for position, values in enumerate(rows):
            db.add(models.KnowledgeSheetRow(sheet_id=sheet.id, position=position,
                                            data={k: v for (k, _label, _t), v in zip(columns, values)}))
    for key, label, value, value_type, unit, hours in VARIABLES:
        db.add(models.KnowledgeVariable(key=key, label=label, value=value, value_type=value_type, unit=unit,
                                        fresh_hours=hours, value_updated_at=now, description="ডেমো"))
    db.commit()
    social = social_demo.seed(db)
    return {"qa": len(QA), "sheets": len(SHEETS), "variables": len(VARIABLES), **social}


def present(db: Session) -> bool:
    return bool(db.query(models.SocialQA.id).filter(models.SocialQA.category.like(f"{TAG} ·%")).first()
                or db.query(models.KnowledgeSheet.id).filter(models.KnowledgeSheet.slug.like("demo-%")).first())
