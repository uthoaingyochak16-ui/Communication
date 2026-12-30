"""Chat intents that act on data (used by routers/agent.py):

* a Google Sheet link in the message → read it (table), or start a bulk
  import (an "import" card the user confirms), or write software data into it
* "… sheet বানাও / export / ডাউনলোড" → PAGE FIRST: the module's own page opens with its own filters set to what
  was asked and its own download tool makes the sheet (``page_plan``, ``?ai_sheet=1``). Only when that page cannot
  express the request (a filter it does not have, no download tool, no export permission) the table is made in the
  chat instead.
* "… তালিকা / list / filter …" → the filtered page when its filters can show exactly that, otherwise a table here
"""
from __future__ import annotations

from typing import Callable, Optional
from datetime import timedelta
from urllib.parse import urlencode
import json

from sqlalchemy.orm import Session

from .. import google_sheets, models, permissions, stages
from . import bulk_import, data_filter

IMPORT_WORDS = ("import", "ইমপোর্ট", "এন্ট্রি দাও", "এন্ট্রি দিন", "এন্ট্রি করো", "entry", "software-এ তোলো", "সফটওয়্যারে",
                "ঢোকাও", "যোগ করো", "যোগ কর", "add these", "upload", "আপলোড", "save these", "লিড হিসেবে", "রেজিস্ট্রেশন হিসেবে")
WRITE_WORDS = ("এই sheet-এ লেখো", "sheet-এ লেখো", "শিটে লেখো", "update", "আপডেট", "append", "edit sheet", "শিট এডিট",
               "sheet এডিট", "write to", "নতুন ট্যাব", "new tab", "replace")
CREATE_WORDS = ("বানাও", "বানান", "বানিয়ে", "তৈরি করো", "তৈরি কর", "তৈরি করুন", "create", "make", "export", "এক্সপোর্ট",
                "নতুন sheet", "নতুন শিট", "ডাউনলোড", "download", "নামাও", "নামিয়ে")
SHEET_WORDS = ("google sheet", "গুগল শিট", "sheet", "শিট", "spreadsheet", "স্প্রেডশিট", "excel", "এক্সেল", "csv")
# a file asked for on its own ("Interested guest-দের excel দাও", "csv download") is a sheet request too
FILE_WORDS = ("excel", "এক্সেল", "csv", "ডাউনলোড", "download", "export", "এক্সপোর্ট")


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


def _reply(text: str, blocks=None, actions=None, provider="tools", model="rules", auto_navigate=None) -> dict:
    return {"response": text, "blocks": blocks or [], "actions": actions or [], "auto_navigate": auto_navigate,
            "provider": provider, "model": model}


def _spec(db: Session, user, message: str, access: dict, llm: Optional[Callable[[str, str], str]]) -> Optional[dict]:
    modules = data_filter.allowed_modules(db, user, access)
    if not modules:
        return None
    stage_names = stages.get_stages(db)
    spec = None
    if llm is not None:
        try:
            raw = data_filter.parse_llm_spec(llm(message, data_filter.spec_prompt(modules, stage_names, message)))
            spec = data_filter.validate(raw, modules) if raw else None
        except Exception:  # noqa: BLE001 — the rules below still answer
            spec = None
    if spec is None:
        spec = data_filter.validate(data_filter.spec_from_rules(db, user, modules, message, stage_names), modules)
    if spec and data_filter.is_drop_stage_request(message):
        module = data_filter.MODULES[spec["module"]]
        if any(field.key == "stage" for field in module.fields):
            dropped = next((stage for stage in stage_names if stage.lower() == "dropped"), None)
            if dropped:
                spec["filters"] = [item for item in spec["filters"] if item["field"] != "stage"]
                spec["filters"].append({"field": "stage", "op": "eq", "value": dropped})
    # Keep a symptom-style guest request useful even if the model only
    # recognizes one spelling. The smart guest filter expands these variants
    # and searches every profile-history source.
    if spec and spec.get("module") == "guests":
        lowered = message.lower()
        # Bengali requests commonly use the possessive form (ঢাকার, কুমিল্লার)
        # while the stored location is the base place name (ঢাকা, কুমিল্লা).
        for item in spec["filters"]:
            if item["field"] == "location":
                place = str(item["value"])
                item["value"] = place[:-2] if place.endswith("ের") else (place[:-1] if place.endswith("র") else place)
        if any(term in lowered for term in ("migraine", "headache", "মাইগ্রেন", "মাথাব্যথা", "মাথা ব্যথা")):
            expanded = "|".join(data_filter._smart_terms(message))
            current = next((item for item in spec["filters"] if item["field"] == "any"), None)
            if current:
                current["value"] = "|".join(data_filter._smart_terms(current["value"]) + data_filter._smart_terms(expanded))
            else:
                spec["filters"].append({"field": "any", "op": "contains", "value": expanded})
    return spec


def filtered_table(db: Session, user, message: str, access: dict, llm=None) -> Optional[dict]:
    """A filtered list for the request, or None when no module fits."""
    spec = _spec(db, user, message, access, llm)
    if spec is None:
        return None
    block = data_filter.run(db, user, spec)
    module = data_filter.MODULES[spec["module"]]
    text = f"{module.label}: মোট {block['total']}টি পাওয়া গেছে" + (" (প্রথম ৫০০টি টেবিলে)" if block["total"] > len(block["rows"]) else "") + "।"
    if block["total"] == 0:
        text = f"{module.label}: এই শর্তে কিছু পাওয়া যায়নি।"
    actions = [{"type": "navigate", "label": f"{module.label} পেজ খুলুন", "to": module.route, "desc": "", "steps": [], "kind": "page"}] if module.route else []
    target_url = module.route
    if module.key == "guests" and module.route:
        # `any` is the agent's smart-profile field; the Guest page calls it smart.
        filters = {}
        for item in spec["filters"]:
            key = "smart" if item["field"] == "any" else item["field"]
            value, op = str(item["value"]), item.get("op", "eq")
            # The visible age filter stores range syntax rather than a separate
            # operator. Preserve what the AI understood when moving to the UI.
            if key == "age":
                try:
                    number = float(value)
                    if op == "gt" and number.is_integer(): value = f"{int(number) + 1}+"
                    elif op == "gte": value = f"{value}+"
                    elif op == "lte": value = f"0-{value}"
                    elif op == "lt": value = f"<{value}"
                except ValueError:
                    pass
            filters[key] = value
        if filters:
            target_url = f"{module.route}?{urlencode({'filters': json.dumps(filters, ensure_ascii=False)})}"
        actions = [{"type": "navigate", "label": "Open guest profiles", "to": target_url, "desc": "", "steps": [], "kind": "page"}]
    return {"block": block, "text": text, "actions": actions, "spec": spec, "target_url": target_url}


# ── page first: which pages can show (and download) a filtered list by themselves ─────────────────────────────
# module → (page route, export permission, {spec field: how it goes into the page's URL})
def _guest_url(route: str, spec: dict) -> tuple[Optional[str], str]:
    filters: dict[str, str] = {}
    query = ""
    for item in spec["filters"]:
        field, op, value = item["field"], item.get("op", "eq"), str(item["value"])
        if field == "any":
            filters["smart"] = value
        elif field in ("stage", "profession", "location"):
            filters[field] = value
        elif field == "age":
            try:
                number = float(value)
                if op == "gt" and number.is_integer():
                    value = f"{int(number) + 1}+"
                elif op == "gte":
                    value = f"{value}+"
                elif op == "lte":
                    value = f"0-{value}"
                elif op == "lt":
                    value = f"<{value}"
            except ValueError:
                pass
            filters["age"] = value
        elif field in ("name", "mobile", "email") and not query:
            query = value  # the page's search box
        else:
            return None, _field_label(spec, field)
    params = {}
    if filters:
        params["filters"] = json.dumps(filters, ensure_ascii=False)
    if query:
        params["q"] = query
    return (f"{route}?{urlencode(params)}" if params else route), ""


def _followup_url(route: str, spec: dict) -> tuple[Optional[str], str]:
    params: dict[str, str] = {}
    for item in spec["filters"]:
        field, value = item["field"], str(item["value"])
        if field == "stage" and item.get("op", "eq") == "eq":
            params["stage"] = value
        elif field == "completed":
            params["status"] = "completed" if data_filter._bool(value) else "pending"
        elif field == "scheduled":
            start, end = data_filter.date_range(value)
            if start is None and end is None:
                return None, _field_label(spec, field)
            if start:
                params["date_from"] = start.date().isoformat()
            if end:
                params["date_to"] = (end - timedelta(days=1)).date().isoformat()
        elif field == "guest" and "q" not in params:
            params["q"] = value
        else:
            return None, _field_label(spec, field)
    return (f"{route}?{urlencode(params)}" if params else route), ""


def _task_url(route: str, spec: dict) -> tuple[Optional[str], str]:
    """করণীয় page: ?tab= (status), ?stage=, ?q= (the page's search box: guest name / phone)."""
    params: dict[str, str] = {}
    for item in spec["filters"]:
        field, value = item["field"], str(item["value"])
        if field == "status" and value.lower() in ("unassigned", "pending", "completed", "followups"):
            params["tab"] = value.lower()
        elif field == "stage" and item.get("op", "eq") == "eq":
            params["stage"] = value
        elif field in ("guest", "mobile") and "q" not in params:
            params["q"] = value
        else:
            return None, _field_label(spec, field)
    return (f"{route}?{urlencode(params)}" if params else route), ""


# module → (page route, export permission — None = the page has no download, how the spec goes into its URL)
PAGE_PLANS = {
    "guests": ("/admin/customers", "guests.export", _guest_url),
    "followups": ("/admin/followups", "followups.export", _followup_url),
    "tasks": ("/admin/tasks", None, _task_url),
}


def _field_label(spec: dict, field: str) -> str:
    module = data_filter.MODULES[spec["module"]]
    return next((f.label for f in module.fields if f.key == field), field)


def page_plan(db: Session, user, spec: dict, want_sheet: bool) -> dict:
    """{"url": … } when the module's own page can show exactly this list (and, for a sheet, download it),
    otherwise {"url": None, "why": "…"} — then the chat makes the table."""
    plan = PAGE_PLANS.get(spec["module"])
    module = data_filter.MODULES[spec["module"]]
    if plan is None:
        return {"url": None, "why": f"{module.label} পেজে এমন ফিল্টার{' ও ডাউনলোড' if want_sheet else ''} নেই"}
    route, export_perm, build = plan
    if want_sheet and export_perm is None:
        return {"url": None, "why": f"{module.label} পেজে এমন ফিল্টার ও ডাউনলোড নেই"}
    url, missing = build(route, spec)
    if url is None:
        return {"url": None, "why": f"{module.label} পেজের ফিল্টারে “{missing}” নেই"}
    if want_sheet and not (permissions.is_legacy_admin(user) or permissions.has_perm(db, user, export_perm)):
        return {"url": None, "why": f"{module.label} পেজ থেকে ডাউনলোডের অনুমতি ({export_perm}) আপনার নেই"}
    if want_sheet:
        url += ("&" if "?" in url else "?") + "ai_sheet=1"
    return {"url": url, "why": ""}


def _understood(spec: dict) -> str:
    module = data_filter.MODULES[spec["module"]]
    labels = {item.key: item.label for item in module.fields}
    conditions = []
    for item in spec["filters"]:
        label = labels.get(item["field"], item["field"])
        value = "আপনার বর্ণনা অনুযায়ী" if item["field"] == "any" else str(data_filter.VALUE_LABELS.get(str(item["value"]), item["value"]))
        conditions.append(f"{label}: {value}")
    return f"চাহিদা বুঝেছি: {module.label}" + (" · " + " · ".join(conditions) if conditions else " · সব রেকর্ড")


def _page_reply(found: dict, plan: dict, want_sheet: bool) -> dict:
    """The page opens by itself (auto_navigate) — no extra button in the chat."""
    module = data_filter.MODULES[found["spec"]["module"]]
    total = found["block"]["total"]
    if total == 0:
        how = f"{module.label} পেজে ফিল্টার বসিয়ে খুলছি — শর্ত বদলে দেখতে পারেন।"
    elif want_sheet:
        how = (f"{module.label} পেজ খুলছি — পেজের নিজের ফিল্টার বসিয়ে ওই পেজের ডাউনলোড টুল দিয়ে sheet (CSV) তৈরি হচ্ছে। "
               "PDF চাইলে একই ডাউনলোড ঘর থেকে নিন।")
    else:
        how = f"{module.label} পেজ খুলছি — পেজের নিজের ফিল্টার বসানো হয়েছে; সেখান থেকে ডাউনলোডও করা যায়।"
    return _reply(f"{_understood(found['spec'])}\n{found['text']}\n{how}", auto_navigate=plan["url"])


def _chat_table_reply(found: dict, why: str, want_sheet: bool) -> dict:
    extra = (f"\n{why} — তাই তালিকাটি এখানে দিলাম; টেবিলের CSV বোতাম দিয়ে sheet নামাতে পারবেন।" if want_sheet and why else
             (f"\n({why} — তাই তালিকা এখানে।)" if why else ""))
    return _reply(f"{_understood(found['spec'])}\n{found['text']}{extra}", blocks=[found["block"]], actions=found["actions"])


def handle(db: Session, user: models.User, message: str, access: dict, llm=None, allow_list: bool = True,
           read_only: bool = False, force_list: bool = False) -> Optional[dict]:
    """A reply for sheet / import / list requests, or None (let the normal chat answer).
    `allow_list` False = only sheet links / sheet creation (the message is a
    navigation or chart request). `read_only` allows viewing sheets and filtered
    lists, but never imports or writes to Google Sheets. `force_list` is the
    explicit chat search tool; it only runs the permission-scoped list parser."""
    text = message.lower()
    if force_list:
        found = filtered_table(db, user, message, access, llm)
        if found is None:
            return _reply(
                "আপনার চাহিদা থেকে কোন তালিকা বা শর্ত বুঝতে পারিনি। সহজ ভাষায় লিখুন—যেমন "
                "“Interested অতিথি” বা “মাথাব্যথা আছে এমন মানুষ”।"
            )
        want = wants_sheet(text)
        plan = page_plan(db, user, found["spec"], want_sheet=want)
        if plan["url"] and (want or found["spec"]["module"] == "guests"):
            return _page_reply(found, plan, want_sheet=want)
        return _chat_table_reply(found, plan["why"] if (want or found["spec"]["module"] == "guests") else "", want_sheet=want)

    url = google_sheets.find_url(message)

    if url:
        if _has(text, IMPORT_WORDS):
            if read_only:
                return _reply("এই AI চ্যাট থেকে Sheet import বা software-এ এন্ট্রি করা যায় না। ডকুমেন্টেশনের ধাপ দেখে পেজে নিজে করুন।")
            target, project_id = bulk_import.guess_target(message, db, user)
            label = bulk_import.TARGETS[target]["label"]
            return _reply(
                f"Sheet-এর সারিগুলো “{label}”-এ এন্ট্রি দেওয়ার আগে নিচে মিলিয়ে দেখুন — কলাম মেলানো, কোন সারি যাবে, "
                "এবং কোথায় যাবে বেছে নিয়ে “নিশ্চিত করে এন্ট্রি দিন” চাপুন। নিশ্চিত না করা পর্যন্ত কিছুই সংরক্ষণ হবে না।",
                blocks=[{"type": "import", "url": url, "target": target, "project_id": project_id}],
            )
        if _has(text, WRITE_WORDS):
            if read_only:
                return _reply("এই AI চ্যাট Google Sheet-এ লেখা বা update করে না। ডকুমেন্টেশনের ধাপ দেখে Sheet নিজে update করুন।")
            found = filtered_table(db, user, message, access, llm)
            if found is None:
                return _reply("কোন ডেটা এই sheet-এ লিখব বুঝতে পারিনি — যেমন লিখুন: “Interested guest-দের তালিকা এই sheet-এ নতুন ট্যাবে লেখো <লিংক>”।")
            if not (permissions.is_legacy_admin(user) or permissions.has_perm(db, user, "sheets.export")):
                return _reply("Google Sheet-এ ডেটা লেখার অনুমতি আপনার নেই (শিট এক্সপোর্ট)।", blocks=[found["block"]])
            mode = "append" if _has(text, ("append", "নিচে যোগ", "শেষে যোগ")) else ("new_tab" if _has(text, ("নতুন ট্যাব", "new tab")) else "replace")
            try:
                out = google_sheets.update_sheet(db, url, found["block"]["columns"], found["block"]["rows"], mode)
            except google_sheets.SheetError as exc:
                return _reply(str(exc), blocks=[found["block"]])
            return _reply(f"Sheet-এ {out['rows']}টি সারি লেখা হয়েছে (ট্যাব: {out['tab']})।\n{out['url']}",
                          blocks=[{"type": "sheet_link", "url": out["url"], "title": out["tab"]}, found["block"]])
        try:
            sheet = google_sheets.read_sheet(db, url, limit=500)
        except google_sheets.SheetError as exc:
            return _reply(str(exc))
        title = sheet.get("title") or "Google Sheet"
        block = {"type": "table", "title": f"{title}{' — ' + sheet['sheet_title'] if sheet.get('sheet_title') else ''} ({sheet['total_rows']} সারি)",
                 "columns": sheet["columns"], "rows": sheet["rows"], "total": sheet["total_rows"], "editable": not read_only}
        return _reply(
            f"Sheet পড়া হয়েছে: {len(sheet['columns'])}টি কলাম, {sheet['total_rows']}টি সারি। "
            + ("Widget থেকে import করা যায় না।" if read_only else "এই সারিগুলো software-এ এন্ট্রি দিতে লিখুন: “এই sheet import করো <লিংক>”।"),
            blocks=[block] if read_only else [block, {"type": "import_hint", "url": url}],
        )

    if wants_sheet(text):
        found = filtered_table(db, user, message, access, llm)
        if found is None:
            return _reply("কোন ডেটা দিয়ে sheet বানাব? যেমন: “ঢাকার Interested অতিথিদের sheet বানাও” বা "
                          "“এই মাসের বাকি ফলোআপের excel দাও”। আমি সংশ্লিষ্ট পেজে ফিল্টার বসিয়ে সেখান থেকেই sheet নামাব।")
        plan = page_plan(db, user, found["spec"], want_sheet=True)
        if plan["url"]:
            return _page_reply(found, plan, want_sheet=True)
        if read_only:
            return _chat_table_reply(found, plan["why"], want_sheet=True)
        if not (permissions.is_legacy_admin(user) or permissions.has_perm(db, user, "sheets.export")):
            return _reply("Google Sheet বানানোর অনুমতি আপনার নেই (শিট এক্সপোর্ট) — তবে টেবিলটি CSV হিসেবে নামাতে পারবেন।", blocks=[found["block"]])
        try:
            out = google_sheets.create_sheet(db, found["block"]["title"], found["block"]["columns"], found["block"]["rows"], user.email or "")
        except google_sheets.SheetError as exc:
            return _reply(f"{exc}\nনিচের টেবিলটি CSV হিসেবে নামাতে পারবেন।", blocks=[found["block"]])
        shared = " (আপনার ইমেইলে edit access দেওয়া হয়েছে)" if out.get("shared") else ""
        return _reply(f"Google Sheet তৈরি হয়েছে — {out['rows']}টি সারি{shared}।\n{out['url']}",
                      blocks=[{"type": "sheet_link", "url": out["url"], "title": out["title"]}, found["block"]],
                      actions=found["actions"])

    if allow_list and data_filter.wants_filtered_list(message):
        found = filtered_table(db, user, message, access, llm)
        if found is not None:
            plan = page_plan(db, user, found["spec"], want_sheet=False)
            if plan["url"] and found["spec"]["module"] == "guests":
                return _page_reply(found, plan, want_sheet=False)
            return _chat_table_reply(found, plan["why"] if found["spec"]["module"] == "guests" else "", want_sheet=False)
    return None


def wants_sheet(text: str) -> bool:
    return (_has(text, SHEET_WORDS) and _has(text, CREATE_WORDS)) or _has(text, ("excel", "এক্সেল", "csv")) \
        or (_has(text, FILE_WORDS) and data_filter.wants_filtered_list(text))
