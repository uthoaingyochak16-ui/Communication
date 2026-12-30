"""Demo conversations, leads and post comments for the Social Inbox, so staff can see how it works before a
real Page / number is connected. Put into the database from the command line (backend folder):

    python -m app.social_demo            # add (earlier demo rows are replaced)
    python -m app.social_demo --remove   # remove only the demo rows

Every demo row is marked by an external id that starts with DEMO_PREFIX. Replies, likes, hides etc. on a demo
row are only stored here and never sent to Meta (see is_demo)."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from sqlalchemy.orm import Session

from . import models, social_guests
from .models import bd_now

DEMO_PREFIX = "demo-"


def is_demo(external_id: Optional[str]) -> bool:
    return str(external_id or "").startswith(DEMO_PREFIX)


# (channel, external id, profile name, name, phone, details, status, staff took over, hours ago, messages)
# messages: (minutes before the last one, direction, sender, text); sender customer | bot | agent
CONVERSATIONS = [
    ("messenger", "demo-m1", "Rashed Ahmed", "রাশেদ আহমেদ", "01700000001",
     "সাফল্যের চাবিকাঠি কোর্সে ভর্তি হতে চান", "complete", False, 1, [
         (14, "in", "customer", "আসসালামু আলাইকুম, কোর্স সম্পর্কে জানতে চাই"),
         (13, "out", "bot", "ওয়ালাইকুম আসসালাম! আপনার নাম ও মোবাইল নম্বরটি দিন, আমাদের প্রতিনিধি যোগাযোগ করবেন।"),
         (9, "in", "customer", "আমার নাম রাশেদ আহমেদ, 01700000001"),
         (8, "out", "bot", "ধন্যবাদ রাশেদ আহমেদ! আপনি কোন বিষয়ে জানতে চান?"),
         (2, "in", "customer", "সাফল্যের চাবিকাঠি কোর্সে ভর্তি হতে চাই"),
         (0, "out", "bot", "ধন্যবাদ! আপনার তথ্য পেয়েছি (01700000001)। শীঘ্রই আমাদের প্রতিনিধি যোগাযোগ করবেন।"),
     ]),
    ("whatsapp", "demo-w1", "Fatema", "ফাতেমা খাতুন", "", "", "collecting", False, 0, [
         (6, "in", "customer", "হ্যালো, প্রোগ্রামের ফি কত?"),
         (5, "out", "bot", "আপনার নাম ও মোবাইল নম্বরটি দিন, আমাদের প্রতিনিধি বিস্তারিত জানাবেন।"),
         (0, "in", "customer", "আমি ফাতেমা খাতুন"),
     ]),
    ("instagram", "demo-i1", "@nusrat.j", "", "", "", "collecting", False, 0, [
         (3, "in", "customer", "Hi 👋"),
         (2, "out", "bot", "আসসালামু আলাইকুম! কীভাবে সাহায্য করতে পারি? আপনার নাম ও মোবাইল নম্বর দিন।"),
         (0, "in", "customer", "ঢাকায় কবে প্রোগ্রাম হবে?"),
     ]),
    ("whatsapp", "demo-w2", "Kamal Hossain", "কামাল হোসেন", "01700000002",
     "মেডিটেশন প্রোগ্রামের তারিখ জানতে চান", "complete", True, 3, [
         (40, "in", "customer", "আমি কামাল হোসেন, 01700000002। মেডিটেশন প্রোগ্রামের তারিখ জানতে চাই"),
         (39, "out", "bot", "ধন্যবাদ কামাল হোসেন! শীঘ্রই আমাদের প্রতিনিধি যোগাযোগ করবেন।"),
         (20, "in", "customer", "শুক্রবারের ব্যাচে সিট আছে?"),
         (0, "out", "agent", "জি, শুক্রবার সকাল ১০টার ব্যাচে এখনো সিট আছে। আপনার নাম লিখে রাখছি।"),
     ]),
    ("messenger", "demo-m2", "Sumaiya Akter", "সুমাইয়া আক্তার", "01700000003",
     "অনলাইন কোর্সে আগ্রহী", "converted", False, 30, [
         (60, "in", "customer", "অনলাইন কোর্স আছে?"),
         (59, "out", "bot", "জি আছে! আপনার নাম ও মোবাইল নম্বর দিন।"),
         (30, "in", "customer", "সুমাইয়া আক্তার 01700000003"),
         (0, "out", "bot", "ধন্যবাদ সুমাইয়া আক্তার! আপনার তথ্য পেয়েছি।"),
     ]),
    ("messenger", "demo-m3", "Jahid Hasan", "জাহিদ হাসান", "01700000004", "", "complete", False, 50, [
         (5, "in", "customer", "জাহিদ হাসান, 01700000004"),
         (4, "out", "bot", "ধন্যবাদ! আপনি কোন বিষয়ে জানতে চান?"),
         (0, "in", "customer", "পরে জানাবো"),
     ]),
    ("messenger", "demo-m4", "Nasrin Jahan", "নাসরিন জাহান", "01700000005",
     "মেয়ের পড়াশোনায় মনোযোগ নিয়ে পরামর্শ চান", "complete", False, 2, [
         (30, "in", "customer", "আমার মেয়ে পড়ায় মন দিতে পারে না, কোনো কোর্স আছে?"),
         (29, "out", "bot", "জি আছে। আপনার নাম ও মোবাইল নম্বরটি দিন, প্রতিনিধি বিস্তারিত জানাবেন।"),
         (10, "in", "customer", "নাসরিন জাহান, 01700000005"),
         (0, "out", "bot", "ধন্যবাদ নাসরিন জাহান! শীঘ্রই আমাদের প্রতিনিধি যোগাযোগ করবেন।"),
     ]),
    ("whatsapp", "demo-w3", "Mizanur Rahman", "মিজানুর রহমান", "01700000006",
     "চট্টগ্রামে প্রোগ্রাম কবে জানতে চান", "complete", True, 6, [
         (90, "in", "customer", "চট্টগ্রামে কবে প্রোগ্রাম হবে?"),
         (89, "out", "bot", "আপনার নাম ও মোবাইল নম্বর দিন, আমরা জানিয়ে দেব।"),
         (60, "in", "customer", "মিজানুর রহমান 01700000006"),
         (30, "out", "agent", "চট্টগ্রামে আগামী মাসের ১৫ তারিখে প্রোগ্রাম আছে। রেজিস্ট্রেশন লিংক পাঠাচ্ছি।"),
         (0, "in", "customer", "ধন্যবাদ, লিংক পেয়েছি"),
     ]),
    ("instagram", "demo-i2", "@arif.hossain", "আরিফ হোসেন", "", "", "collecting", False, 0.5, [
         (8, "in", "customer", "Assalamu alaikum"),
         (7, "out", "bot", "ওয়ালাইকুম আসসালাম! আপনার নাম ও মোবাইল নম্বর দিন।"),
         (0, "in", "customer", "আমি আরিফ হোসেন। ফি কত?"),
     ]),
    ("messenger", "demo-m5", "Tania Islam", "", "01712345678", "", "collecting", False, 4, [
         (12, "in", "customer", "01712345678"),
         (11, "out", "bot", "নম্বরটি পেয়েছি, ধন্যবাদ! আপনার নামটি লিখুন।"),
         (0, "in", "customer", "পরে বলব"),
     ]),
    ("whatsapp", "demo-w4", "Habibur Rahman", "হাবিবুর রহমান", "01700000007",
     "অফিসের ২০ জনের জন্য গ্রুপ প্রোগ্রাম চান", "complete", False, 12, [
         (50, "in", "customer", "আমাদের অফিসের ২০ জনের জন্য প্রোগ্রাম করা যাবে?"),
         (49, "out", "bot", "জি! আপনার নাম ও মোবাইল নম্বর দিন।"),
         (20, "in", "customer", "হাবিবুর রহমান, 01700000007"),
         (0, "out", "bot", "ধন্যবাদ হাবিবুর রহমান! শীঘ্রই আমাদের প্রতিনিধি যোগাযোগ করবেন।"),
     ]),
    ("messenger", "demo-m6", "Rokeya Begum", "রোকেয়া বেগম", "01700000008",
     "মাথাব্যথা ও ঘুমের সমস্যার জন্য মেডিটেশন", "converted", False, 72, [
         (40, "in", "customer", "ঘুম হয় না, মেডিটেশন কি সাহায্য করবে?"),
         (39, "out", "bot", "আপনার নাম ও মোবাইল নম্বর দিন, প্রতিনিধি পরামর্শ দেবেন।"),
         (5, "in", "customer", "রোকেয়া বেগম 01700000008"),
         (0, "out", "bot", "ধন্যবাদ রোকেয়া বেগম! আপনার তথ্য পেয়েছি।"),
     ]),
    ("instagram", "demo-i3", "@sabbir_dhk", "সাব্বির আহমেদ", "01700000009",
     "অনলাইন ক্লাসের সময় জানতে চান", "complete", False, 20, [
         (15, "in", "customer", "Online class kokhon hoy?"),
         (14, "out", "bot", "আপনার নাম ও মোবাইল নম্বর দিন, সময়সূচি পাঠিয়ে দেব।"),
         (0, "in", "customer", "সাব্বির আহমেদ 01700000009"),
     ]),
    ("whatsapp", "demo-w5", "+8801700000010", "", "", "", "collecting", False, 0.2, [
         (0, "in", "customer", "হ্যালো"),
     ]),
    ("whatsapp", "demo-w6", "Rashed", "রাশেদ আহমেদ", "01700000001", "সন্ধ্যার ব্যাচের সময় জানতে চান", "complete", False, 0.3, [
         (3, "in", "customer", "আসসালামু আলাইকুম, আমি রাশেদ। মেসেঞ্জারে কথা হয়েছিল। সন্ধ্যার ব্যাচ কয়টায়?"),
         (0, "out", "agent", "সন্ধ্যার ব্যাচ সন্ধ্যা ৬টা থেকে ৮টা।"),
     ]),
    ("instagram", "demo-i4", "@jahid.h", "জাহিদ হাসান", "01700000004", "ইনস্টাগ্রাম থেকে কোর্সের তথ্য চান", "complete", False, 26, [
         (4, "in", "customer", "কোর্স কবে শুরু? আমার নম্বর 01700000004"),
         (0, "out", "bot", "ধন্যবাদ! শীঘ্রই আমাদের প্রতিনিধি যোগাযোগ করবেন।"),
     ]),
]
# conversations that stay a separate profile although the number matches, to show "duplicate → merge"
SEPARATE_PROFILE = {"demo-i4"}

# demo Pages / numbers (inactive, so Meta never routes anything to them) to show several accounts in one inbox
DEMO_CHANNELS = [
    ("page1", "messenger", "900000000001", "[ডেমো] Quantum Foundation Page"),
    ("page2", "messenger", "900000000002", "[ডেমো] Quantum Method Page"),
    ("insta", "instagram", "900000000003", "[ডেমো] @quantumfoundation"),
    ("wa1", "whatsapp", "900000000004", "[ডেমো] Admissions WhatsApp"),
    ("wa2", "whatsapp", "900000000005", "[ডেমো] Helpline WhatsApp"),
]
# which demo account each demo guest wrote to (by external id); comments: Facebook → page1, Instagram → insta
CONTACT_ACCOUNT = {
    "demo-m1": "page1", "demo-m2": "page1", "demo-m4": "page1", "demo-m3": "page2", "demo-m5": "page2", "demo-m6": "page2",
    "demo-i1": "insta", "demo-i2": "insta", "demo-i3": "insta",
    "demo-w1": "wa1", "demo-w2": "wa1", "demo-w4": "wa1", "demo-w3": "wa2", "demo-w5": "wa2", "demo-w6": "wa2",
    "demo-i4": "insta",
}

# where some demo guests came from (set on the contact and on their first message), as Meta's "referral" gives it
SOURCES = {
    "demo-m1": {"kind": "ad", "ad_id": "demo-ad-1", "title": "সাফল্যের চাবিকাঠি — নতুন ব্যাচে ভর্তি চলছে"},
    "demo-i1": {"kind": "ad", "ad_id": "demo-ad-2", "title": "মেডিটেশন প্রোগ্রাম, শুক্রবার সকাল ১০টা"},
    "demo-w1": {"kind": "ad", "ad_id": "demo-ad-3", "title": "প্রোগ্রাম ফি ও তারিখ জানতে WhatsApp করুন",
                "url": "https://fb.me/demo-ad"},
    "demo-m4": {"kind": "post", "post_id": "demo-p3", "title": "শুক্রবার বিশেষ মেডিটেশন সেশন"},
    "demo-w4": {"kind": "ad", "ad_id": "demo-ad-3", "title": "প্রোগ্রাম ফি ও তারিখ জানতে WhatsApp করুন"},
    "demo-i3": {"kind": "link", "ref": "website-footer", "title": "ওয়েবসাইটের লিংক"},
}

# demo personal details (তথ্য) and lead entries: (external id, days ago, program, note, edited later)
PROFILES = {
    "demo-m1": {"district": "ঢাকা", "profession": "ব্যবসায়ী", "email": "rashed.demo@example.com"},
    "demo-w4": {"district": "গাজীপুর", "profession": "অফিস ম্যানেজার", "extra": [{"label": "প্রতিষ্ঠান", "value": "ডেমো টেক্সটাইল লি."}]},
    "demo-m6": {"district": "চট্টগ্রাম", "age": "৫২", "gender": "মহিলা"},
}
LEADS = [  # (external id, days ago, program, note, edited later, made by: human | ai | auto)
    ("demo-m1", 0, "সাফল্যের চাবিকাঠি কোর্স", "সন্ধ্যার ব্যাচ চান", False, "human"),
    ("demo-w4", 0, "অফিসের গ্রুপ প্রোগ্রাম", "২০ জন, শুক্রবার সুবিধা", True, "human"),
    ("demo-m6", 1, "মেডিটেশন কোর্স", "ঘুমের সমস্যা", False, "ai"),
    ("demo-i3", 2, "অনলাইন ক্লাস", "", False, "auto"),
    ("demo-m1", 3, "ওরিয়েন্টেশন", "আগের দিন ফোন করেছিলেন", False, "human"),
    ("demo-m3", 1, "", "", False, "auto"),
]

# (platform, comment id, post id, from, message, post text, status, liked, reply, hours ago, in thread)
COMMENTS = [
    ("facebook", "demo-c1", "demo-p1", "Abdul Karim", "কবে শুরু হবে? ফি কত?",
     "সাফল্যের চাবিকাঠি কোর্স — নতুন ব্যাচে ভর্তি চলছে!", "new", False, "", 0.2, False),
    ("facebook", "demo-c2", "demo-p1", "Shirin Sultana", "আলহামদুলিল্লাহ, খুব উপকারী কোর্স 🌸",
     "সাফল্যের চাবিকাঠি কোর্স — নতুন ব্যাচে ভর্তি চলছে!", "replied", True, "ধন্যবাদ! আপনার জন্য শুভকামনা।", 5, False),
    ("instagram", "demo-c3", "demo-p2", "tanvir_ahmed", "Price koto?",
     "মেডিটেশন প্রোগ্রাম, শুক্রবার সকাল ১০টা", "new", False, "", 1, False),
    ("facebook", "demo-c4", "demo-p1", "Loan Offer BD", "সহজে লোন নিন! এখনই ক্লিক করুন www.example.com",
     "সাফল্যের চাবিকাঠি কোর্স — নতুন ব্যাচে ভর্তি চলছে!", "hidden", False, "", 8, False),
    ("facebook", "demo-c5", "demo-p1", "Abdul Karim", "ঢাকায় কোথায় হবে?",
     "সাফল্যের চাবিকাঠি কোর্স — নতুন ব্যাচে ভর্তি চলছে!", "new", False, "", 0.1, True),
    ("facebook", "demo-c6", "demo-p3", "Mahmuda Khanam", "রেজিস্ট্রেশন লিংক দিন প্লিজ",
     "শুক্রবার বিশেষ মেডিটেশন সেশন — সবাই আমন্ত্রিত", "new", False, "", 0.5, False),
    ("facebook", "demo-c7", "demo-p3", "Rafiq Uddin", "MashaAllah 🤲",
     "শুক্রবার বিশেষ মেডিটেশন সেশন — সবাই আমন্ত্রিত", "replied", True, "জাযাকাল্লাহ খাইরান!", 3, False),
    ("instagram", "demo-c8", "demo-p2", "nadia.rahman", "Online e join kora jabe?",
     "মেডিটেশন প্রোগ্রাম, শুক্রবার সকাল ১০টা", "replied", False, "জি, অনলাইনেও যোগ দিতে পারবেন। বিস্তারিত ইনবক্সে জানাচ্ছি।", 6, False),
    ("facebook", "demo-c9", "demo-p3", "Cheap Followers", "ফ্রি ফলোয়ার পেতে ইনবক্স করুন!!!",
     "শুক্রবার বিশেষ মেডিটেশন সেশন — সবাই আমন্ত্রিত", "hidden", False, "", 9, False),
    ("facebook", "demo-c10", "demo-p1", "Kawsar Ahmed", "ভালো লাগলো 👍",
     "সাফল্যের চাবিকাঠি কোর্স — নতুন ব্যাচে ভর্তি চলছে!", "done", True, "", 20, False),
    ("instagram", "demo-c11", "demo-p4", "farhana_s", "Chittagong e kobe?",
     "নতুন ব্যাচ শুরু — চট্টগ্রাম ও সিলেট", "new", False, "", 2, False),
    ("facebook", "demo-c12", "demo-p3", "Selina Parvin", "বাচ্চাদের জন্য আলাদা ক্লাস আছে?",
     "শুক্রবার বিশেষ মেডিটেশন সেশন — সবাই আমন্ত্রিত", "new", False, "", 1.5, False),
]


# Social Inbox → জানানোর তালিকা: topics guests asked to hear about later (title starts with NOTIFY_MARK = demo)
NOTIFY_MARK = "[ডেমো] "
NOTIFY_TOPICS = [  # (title, keywords, status, auto share, update text, days ago, [(external id, question, status, days ago)])
    ("ডিসেম্বরের সাফল্যের চাবিকাঠি কোর্সের তারিখ", "সাফল্যের চাবিকাঠি, কোর্স, ডিসেম্বর, তারিখ", "open", True, "", 3, [
        ("demo-m1", "ডিসেম্বরে সাফল্যের চাবিকাঠি কোর্স কবে শুরু হবে? জানালে ভর্তি হব।", "waiting", 3),
        ("demo-w1", "পরের ব্যাচের তারিখ হলে জানাবেন প্লিজ।", "waiting", 2),
        ("demo-m3", "ডিসেম্বরের কোর্সের সময়সূচি পেলে জানাবেন।", "waiting", 1),
    ]),
    ("চট্টগ্রাম শাখার নতুন ঠিকানা", "চট্টগ্রাম, শাখা, ঠিকানা, অফিস", "update", True,
     "চট্টগ্রাম শাখা এখন জিইসি মোড়, ২য় তলায় (আগের ভবনের পাশে)। সকাল ১০টা–সন্ধ্যা ৭টা খোলা।", 6, [
        ("demo-m2", "চট্টগ্রাম অফিস কি সরেছে? নতুন ঠিকানা দিলে জানাবেন।", "notified", 6),
        ("demo-w2", "চট্টগ্রামে নতুন অফিস কোথায় হবে জানাবেন।", "waiting", 4),
    ]),
    ("অনলাইন ব্যাচের ফি ও ছাড়", "অনলাইন, ব্যাচ, ফি, ছাড়", "done", False,
     "অনলাইন ব্যাচের ফি ৫,৫০০ টাকা; শিক্ষার্থীদের জন্য ১০% ছাড়।", 12, [
        ("demo-m4", "অনলাইন ব্যাচে কোনো ছাড় আছে কিনা জানাবেন।", "done", 12),
        ("demo-i1", "online batch er fee koto hobe janaben", "notified", 10),
        ("demo-m5", "অনলাইনে করলে ফি কত, পরে জানাবেন।", "cancelled", 9),
    ]),
]


def clear(db: Session) -> dict:
    contacts = db.query(models.SocialContact).filter(models.SocialContact.external_id.like(f"{DEMO_PREFIX}%")).all()
    guest_ids = {c.guest_id for c in contacts if c.guest_id}
    # the notify list first: demo topics (and every request under them), and any request of a demo guest
    demo_topics = [t.id for t in db.query(models.NotifyTopic.id).filter(models.NotifyTopic.title.like(f"{NOTIFY_MARK}%"))]
    db.query(models.NotifyRequest).filter(
        models.NotifyRequest.topic_id.in_(demo_topics or [-1])
        | models.NotifyRequest.contact_id.in_([c.id for c in contacts] or [-1])).delete(synchronize_session=False)
    db.query(models.NotifyTopic).filter(models.NotifyTopic.id.in_(demo_topics or [-1])).delete(synchronize_session=False)
    db.flush()
    # the demo leads too (do not rely on the database cascade: it is off on SQLite, and adding the demo data a
    # second time then failed on the leads' "one per contact per day" rule)
    db.query(models.SocialLead).filter(models.SocialLead.contact_id.in_([c.id for c in contacts] or [-1])).delete(
        synchronize_session=False)
    db.flush()
    for contact in contacts:
        db.delete(contact)  # messages go with it (cascade)
    db.flush()
    for guest_id in guest_ids:  # a demo profile that holds no real conversation
        if not db.query(models.SocialContact.id).filter(models.SocialContact.guest_id == guest_id).first():
            db.query(models.SocialLead).filter(models.SocialLead.guest_id == guest_id).update(
                {models.SocialLead.guest_id: None}, synchronize_session=False)
            db.query(models.SocialGuest).filter(models.SocialGuest.id == guest_id).delete(synchronize_session=False)
    comments = (db.query(models.SocialPostComment)
                .filter(models.SocialPostComment.comment_id.like(f"{DEMO_PREFIX}%"))
                .delete(synchronize_session=False))
    db.query(models.SocialPost).filter(models.SocialPost.post_id.like(f"{DEMO_PREFIX}%")).delete(synchronize_session=False)
    db.query(models.SocialPostReply).filter(models.SocialPostReply.post_id.like(f"{DEMO_PREFIX}%")).delete(synchronize_session=False)
    db.flush()
    db.query(models.SocialChannel).filter(
        models.SocialChannel.external_id.in_([ext for _key, _ch, ext, _name in DEMO_CHANNELS]),
        models.SocialChannel.display_name.like("[ডেমো]%"),
    ).delete(synchronize_session=False)
    db.commit()
    return {"contacts": len(contacts), "comments": comments}


def seed(db: Session) -> dict:
    """Replaces any earlier demo rows with a fresh set (times relative to now)."""
    clear(db)
    now = bd_now()
    accounts = {}
    for key, channel, ext, name in DEMO_CHANNELS:
        row = models.SocialChannel(channel=channel, external_id=ext, display_name=name, active=False, legacy=False)
        db.add(row)
        db.flush()
        accounts[key] = row.id
    for channel, ext, profile, name, phone, details, status, _paused, hours, messages in CONVERSATIONS:
        last_at = now - timedelta(hours=hours)
        contact = models.SocialContact(
            channel=channel, external_id=ext, channel_id=accounts.get(CONTACT_ACCOUNT.get(ext, "")), profile_name=profile, name=name, phone=phone, details=details,
            # automatic messages start off in every conversation (`paused` only meant "staff took over")
            status=status, bot_paused=True, bot_state={}, created_at=last_at - timedelta(minutes=messages[0][0]),
            completed_at=last_at if status in ("complete", "converted") else None,
        )
        if ext in PROFILES:
            contact.profile = PROFILES[ext]
        source = SOURCES.get(ext)
        if source:
            contact.source = {**source, "at": (last_at - timedelta(minutes=messages[0][0])).isoformat(timespec="seconds")}
        db.add(contact)
        db.flush()
        for index, (minutes, direction, sender, text) in enumerate(messages):
            at = last_at - timedelta(minutes=minutes)
            # the newest guest message of an open lead stays unread, to show the unread badge
            unread = direction == "in" and status == "collecting" and index == len(messages) - 1
            db.add(models.SocialMessage(
                contact_id=contact.id, direction=direction, sender=sender, body=text, status="received" if direction == "in" else "sent",
                provider_message_id=f"{ext}-m{index}",  # a demo id, so reactions can be tried (never sent to Meta)
                sent_by="customer" if direction == "in" else ("ai" if sender == "bot" else "user"),
                created_at=at, read_at=None if unread else at, source=source if source and index == 0 else None,
            ))
            if direction == "in":
                contact.last_inbound_at = at
        contact.last_message_at = last_at
    by_ext = {c.external_id: c for c in db.query(models.SocialContact).filter(models.SocialContact.external_id.like(f"{DEMO_PREFIX}%"))}
    # one profile per person (same number → same profile), except the ones kept apart to show merging
    for ext, contact in sorted(by_ext.items(), key=lambda kv: (kv[0] in SEPARATE_PROFILE, kv[0])):
        if ext in SEPARATE_PROFILE:
            guest = models.SocialGuest(name=contact.name, phone=contact.phone, details=contact.details, profile={}, extra=[],
                                       created_at=contact.created_at)
            db.add(guest)
            db.flush()
            contact.guest_id = guest.id
        else:
            guest = social_guests.ensure_guest(db, contact)
            guest.details = guest.details or contact.details or ""
        profile = dict(contact.profile or {})
        if profile:
            guest.email = guest.email or social_guests.clean_email(profile.pop("email", ""))
            guest.extra = guest.extra or profile.pop("extra", [])
            guest.profile = {**(guest.profile or {}), **{k: v for k, v in profile.items() if k in social_guests.PROFILE_KEYS}}
        db.flush()
    staff = db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.deleted_at.is_(None)).first()
    for ext, days, program, note, edited, via in LEADS:
        contact = by_ext[ext]
        made = now - timedelta(days=days, hours=1)
        profile = contact.profile or {}
        db.add(models.SocialLead(
            contact_id=contact.id, guest_id=contact.guest_id, created_via=via,
            lead_date=made.date(), name=contact.name, phone=contact.phone, channel=contact.channel,
            channel_id=contact.channel_id, channel_name=contact.social_channel.display_name if contact.social_channel else "",
            source=contact.source or {}, extra=profile.get("extra") or [],
            data={k: v for k, v in {"district": profile.get("district", ""), "profession": profile.get("profession", ""),
                                    "details": contact.details, "program": program, "note": note}.items() if v},
            created_by=staff.id if staff and via == "human" else None, created_at=made,
            updated_by=staff.id if staff and edited else None, updated_at=made + timedelta(minutes=40) if edited else None,
        ))
    # each demo post once (its text lives in social_posts, comments only point at it)
    posts: dict[str, tuple] = {}
    for platform, _cid, post, _who, _text, post_text, _status, _liked, _reply, hours, _thread in COMMENTS:
        if post not in posts or hours > posts[post][2]:
            posts[post] = (platform, post_text, hours)
    for post, (platform, post_text, hours) in posts.items():
        db.add(models.SocialPost(
            channel_id=accounts["insta" if platform == "instagram" else "page1"], platform=platform, page_id="demo-page",
            post_id=post, message=post_text, media_type="text", created_time=now - timedelta(hours=hours + 24),
            reactions=12 + len(post) * 3, comments=sum(1 for c in COMMENTS if c[2] == post), shares=2, views=1500, reach=900,
            last_comment_at=now - timedelta(hours=min(c[9] for c in COMMENTS if c[2] == post)), synced_at=now))
    for platform, cid, post, who, text, post_text, status, liked, reply, hours, thread in COMMENTS:
        at = now - timedelta(hours=hours)
        db.add(models.SocialPostComment(
            platform=platform, page_id="demo-page", post_id=post, comment_id=cid,
            channel_id=accounts["insta" if platform == "instagram" else "page1"],
            parent_id="demo-c1" if thread else post, from_name=who, message=text, post_text="",
            post_url="", source="demo", status=status, liked=liked, reply_text=reply,
            replied_at=at + timedelta(minutes=10) if reply else None, received_at=at,
        ))
    # Social Inbox → জানানোর তালিকা
    notify = 0
    for title, keywords, status, auto, update, days, people in NOTIFY_TOPICS:
        made = now - timedelta(days=days)
        topic = models.NotifyTopic(title=NOTIFY_MARK + title, keywords=keywords, status=status, auto_share=auto,
                                   update_text=update, update_source={"kind": "staff", "label": "ডেমো"} if update else None,
                                   update_at=made + timedelta(days=1) if update else None, created_at=made,
                                   closed_at=made + timedelta(days=3) if status == "done" else None)
        db.add(topic)
        db.flush()
        for ext, question, req_status, ago in people:
            contact = by_ext.get(ext)
            if contact is None:
                continue
            asked = now - timedelta(days=ago)
            told = asked + timedelta(days=1) if req_status in ("notified", "done") else None
            db.add(models.NotifyRequest(
                topic_id=topic.id, contact_id=contact.id, question=question, status=req_status, created_at=asked,
                sent_text=update if told else "", notified_at=told,
                done_at=told + timedelta(hours=3) if req_status == "done" and told else None))
            notify += 1
    db.commit()
    return {"contacts": len(CONVERSATIONS), "comments": len(COMMENTS), "leads": len(LEADS), "notify": notify}


if __name__ == "__main__":
    import sys

    from .database import SessionLocal

    with SessionLocal() as session:
        if "--remove" in sys.argv[1:]:
            print("removed:", clear(session))
        else:
            print("added:", seed(session))
