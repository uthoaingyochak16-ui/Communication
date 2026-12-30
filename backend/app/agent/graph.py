"""Graphs for the AI chat, worked out with pandas (user, 23 Dec 2026: "AI ke pandas framework daw jate jekono topic er upor
graph banate pare ... data analysis korle graph chart sete explain korte pare").

Input = what `data_analyze` / the ready reports (`analyze`) already read in the person's own scope, never numbers the
model wrote; so a graph shows nothing the person may not see. Output = chart blocks for the chat (ChatChart.jsx) + facts
(total, highest, change, correlation …) the model explains the graph with. The model picks a type and ready
calculations; it never gets to run Python of its own.

pandas is imported on first use: a worker that never draws does not carry its memory.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from ..models import bd_now
from .data_analysis import PERIODS, UNKNOWN

TYPES = ("auto", "none", "bar", "hbar", "line", "area", "pie", "donut")
CALCS = ("percent", "cumulative", "change_pct", "moving_average", "trend")
CALC_BN = {"percent": "মোটের শতাংশ", "cumulative": "জমতে জমতে মোট", "change_pct": "আগেরটির তুলনায় % বদল",
           "moving_average": "চলমান গড় (৩)", "trend": "প্রবণতা"}
OTHER = "অন্যান্য"
MAX_BARS, MAX_SLICES, MAX_LINES, MAX_CHARTS = 15, 6, 6, 3
_FREQ = {"day": "D", "week": "W-SUN", "month": "M", "year": "Y"}
_TABLE_BN = {"registrations": "রেজিস্ট্রেশন", "customers": "অতিথি", "tasks": "করণীয়", "social_messages": "ইনবক্সের মেসেজ",
             "social_contacts": "ইনবক্সের অতিথি", "projects": "প্রোগ্রাম", "social_leads": "লিড", "call_logs": "কল"}
_PERIOD_BN = {"day": "দিন", "week": "সপ্তাহ", "month": "মাস", "year": "বছর", "weekday": "বার", "hour": "ঘণ্টা"}
INBOX = "নতুন কথোপকথন"  # thousands beside a few leads: a graph of its own
_ADDS_UP = ("count", "sum")  # only these may be totalled, shown as a share or filled with 0

# ready reports: topic → [(list in the report, label field, [(field, name)], title, adds up)]
_BY_TIME = ("by_time", "time", [("leads", "নতুন লিড"), ("registrations", "রেজিস্ট্রেশন"), ("inbox", INBOX)], "সময় অনুযায়ী", True)
REPORTS: dict[str, list[tuple]] = {
    "overview": [("counts", "label", [("value", "সংখ্যা")], "সারাংশ", False), _BY_TIME],
    "weekly": [_BY_TIME],
    "team": [("people", "name", [("leads", "লিড"), ("completed", "সম্পন্ন"), ("converted", "রূপান্তর")], "বাণীবাহক অনুযায়ী কাজ", True)],
    "funnel": [("steps", "label", [("count", "জন")], "ধাপ অনুযায়ী কতজন", False)],
    "sources": [("lead_sources", "source", [("leads", "লিড"), ("converted", "রূপান্তর")], "উৎস অনুযায়ী লিড", True),
                ("programs", "program", [("registrations", "রেজিস্ট্রেশন"), ("attended", "উপস্থিত")], "প্রোগ্রাম অনুযায়ী রেজিস্ট্রেশন", True)],
    "districts": [("rows", "district", [("guests", "অতিথি")], "জেলা অনুযায়ী অতিথি", True)],
    "topics": [("topics", "topic", [("count", "মেসেজ")], "বিষয় অনুযায়ী মেসেজ", False)],
    "needs": [("problems_of_guests", "problem", [("guests", "অতিথি")], "সমস্যা অনুযায়ী অতিথি", False),
              ("asked_topics", "topic", [("messages", "মেসেজ")], "কোন বিষয়ে জানতে চান", False)],
    "growth": [("levels", "label", [("count", "অতিথি")], "কোন ধাপে কতজন অতিথি", True)],
    "cohorts": [("cohorts", "month", [("new_guests", "নতুন অতিথি"), ("returned", "ফিরেছেন")], "মাস অনুযায়ী নতুন অতিথি ও ফেরা", True)],
    "sla": [("overdue_followups", "name", [("count", "ফলোআপ")], "পেরিয়ে যাওয়া ফলোআপ", True)],
    "suggestions": [("by_suggestion", "suggestion", [("suggested", "পরামর্শ"), ("joined", "যোগ দিয়েছেন")], "পরামর্শ ও যোগদান", True)],
    "forecast": [("programs", "program", [("registrations", "এখন পর্যন্ত"), ("expected", "অনুমান")], "প্রোগ্রামের রেজিস্ট্রেশন: এখন ও অনুমান", False)],
}


def spec(raw: Any) -> dict[str, Any]:
    """The `chart` argument: "none", a type, or {"type", "title", "calc": [...]}. Anything unknown = auto."""
    raw = {"type": raw} if isinstance(raw, str) else raw if isinstance(raw, dict) else {}
    kind = str(raw.get("type") or "auto").lower()
    calc = raw.get("calc")
    calc = [calc] if isinstance(calc, str) else calc if isinstance(calc, list) else []
    return {"type": kind if kind in TYPES else "auto", "title": " ".join(str(raw.get("title") or "").split())[:120],
            "calc": [c for c in CALCS if c in calc]}


ASKED = re.compile(r"গ্রাফ|চার্ট|লেখচিত্র|\b(gra+ph?|pra+ph|gharph|garph|chart|charts|graphs|diagram)(e|er|ta|ti|gulo|akare)?\b", re.I)


def asked(question: str) -> bool:
    """The person asked for a graph in their own words (typing slips too)."""
    return bool(ASKED.search(question or ""))


NUDGE = ("ব্যবহারকারী গ্রাফ / চার্ট চেয়েছেন, কিন্তু এখনো কোনো গ্রাফ দেখানো হয়নি। শুধু লেখা দিয়ে উত্তর শেষ করবে না: এখনই analyze বা "
         "data_analyze ডাকো \"chart\" সহ (ভাগ করার মতো group_by বা সময় দিয়ে), তারপর গ্রাফটি বুঝিয়ে বলো। শুধু এই ক্ষেত্রে গ্রাফ ছাড়া উত্তর দাও: "
         "অনুমতি নেই, দেখানোর মতো ডেটা নেই (তাহলে সেটাই স্পষ্ট বলো), বা তিনি গ্রাফ বানাতে বলেননি (যেমন শুধু নিয়ম জানতে চান)।")


def _dims(a: dict) -> list[dict]:
    group = a.get("group_by")
    group = group if isinstance(group, list) else [group] if group else []
    return [g if isinstance(g, dict) else {"column": str(g)} for g in group]


def _frame(out: dict):
    """The analysis result as a table: rows = labels, columns = series."""
    import pandas as pd

    if out.get("table_rows"):
        return pd.DataFrame([r["cells"] for r in out["table_rows"]], index=[str(r["value"]) for r in out["table_rows"]],
                            columns=[str(c) for c in out["columns"]])
    groups = out.get("groups") or []
    if not groups:
        return pd.DataFrame()
    names = [n for n in (out.get("then_measures") or out.get("measures") or []) if n in groups[0]]
    labels = []
    for g in groups:
        keys = g.get("keys") or ([g["value"]] if "value" in g else [v for k, v in g.items() if k not in names])
        labels.append(" · ".join(str(k) for k in keys))
    return pd.DataFrame([[g.get(n) for n in names] for g in groups], index=labels, columns=names)


def _fill_time(df, period: str, adds_up: dict[str, bool]):
    """A day / week / month nobody registered on is missing from the groups: put it back (0 for counts, a gap for
    averages), else the line runs straight over it."""
    import pandas as pd

    def stamp(label: str):
        return pd.Period(pd.Timestamp.fromisocalendar(int(label[:4]), int(label[6:]), 1) if period == "week" else label,
                         freq=_FREQ[period])

    df = df[df.index != UNKNOWN]
    if len(df) < 2:
        return df, False
    df = df.copy()
    df.index = pd.PeriodIndex([stamp(str(i)) for i in df.index])
    span = pd.period_range(df.index.min(), df.index.max(), freq=_FREQ[period])
    if len(span) <= 400:
        df = df.sort_index().reindex(span)
        for col in df.columns:
            if adds_up.get(col):
                df[col] = df[col].fillna(0)
    show = {"day": "%d/%m/%y", "month": "%m/%Y", "year": "%Y"}
    df.index = ([p.start_time.strftime("%d/%m/%y") for p in df.index] if period == "week"
                else [p.strftime(show[period]) for p in df.index])
    return df, span[-1].start_time <= pd.Timestamp(bd_now().replace(tzinfo=None)) <= span[-1].end_time


def _round(value: Any) -> Optional[float]:
    if value is None or value != value or value in (float("inf"), float("-inf")):
        return None
    value = round(float(value), 2)
    return int(value) if value == int(value) else value


def _facts(df, is_time: bool, adds_up: dict[str, bool]) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    for col in list(df.columns)[:8]:
        s = df[col].dropna()
        if s.empty:
            continue
        f = {"highest": [str(s.idxmax()), _round(s.max())], "lowest": [str(s.idxmin()), _round(s.min())],
             "average": _round(s.mean()), "median": _round(s.median())}
        if adds_up.get(col):
            f["total"] = _round(s.sum())
            if s.sum():
                f["highest_share_pct"] = _round(100 * s.max() / s.sum())
        if is_time and len(s) >= 2:
            f["first"], f["last"] = _round(s.iloc[0]), _round(s.iloc[-1])
            if s.iloc[0]:
                f["change_pct"] = _round(100 * (s.iloc[-1] - s.iloc[0]) / abs(s.iloc[0]))
        facts[str(col)] = f
    if len(df.columns) == 2 and len(df.dropna()) >= 5:
        r = _round(df.iloc[:, 0].corr(df.iloc[:, 1]))
        if r is not None:
            facts["correlation"] = r
    return facts


def _calculate(df, calcs: list[str], is_time: bool, adds_up: dict[str, bool]):
    """(table, what was done, what could not be done)"""
    import numpy as np

    done, skipped, base_cols = [], [], list(df.columns)
    for calc in calcs:
        if calc == "percent":
            if not all(adds_up.get(c) for c in df.columns) or not df.sum().all():
                skipped.append("percent: গড় / হার-এর মোট হয় না")
                continue
            df = 100 * df / df.sum()
        elif not is_time:
            skipped.append(f"{calc}: শুধু সময় (day / week / month / year) ধরে ভাগ করলে হয়")
            continue
        elif calc == "cumulative":
            if not all(adds_up.get(c) for c in df.columns):
                skipped.append("cumulative: গড় / হার জমা করা যায় না")
                continue
            df = df.cumsum()
        elif calc == "change_pct":
            df = 100 * df.pct_change(fill_method=None)
        elif calc in ("moving_average", "trend"):
            if len(df) < 4:
                skipped.append(f"{calc}: অন্তত ৪টি সময় লাগে")
                continue
            for col in base_cols[:3]:
                name = f"{col} ({CALC_BN[calc]})"
                if calc == "moving_average":
                    df[name] = df[col].rolling(3).mean()
                    continue
                ok = df[col].notna().to_numpy()
                x = np.arange(len(df))
                if ok.sum() >= 4:
                    slope, base = np.polyfit(x[ok], df[col].to_numpy(dtype=float)[ok], 1)
                    df[name] = base + slope * x
        done.append(calc)
    return df, done, skipped


def _by_unit(df, units: dict[str, str]) -> list:
    """Never two units on one axis: people, percent and an average each get a graph of their own."""
    parts: dict[str, list] = {}
    for col in df.columns:
        parts.setdefault(units.get(str(col).split(" (")[0], ""), []).append(col)
    return [df[cols] for cols in parts.values()]


def _block(title: str, kind: str, df) -> dict[str, Any]:
    return {"type": "chart", "title": title, "chart_type": kind, "labels": [str(i) for i in df.index],
            "series": [{"name": str(c), "data": [_round(v) for v in df[c]]} for c in df.columns]}


def draw(df, want: dict, title: str, *, period: str = "", ordered: bool = False, adds_up: Optional[dict[str, bool]] = None,
         overlap: bool = False, cut: bool = False, units: Optional[dict[str, str]] = None) -> tuple[list[dict], dict[str, Any]]:
    """(chart blocks, what the model is told). ordered = the labels have their own order (age bands, weekdays)."""
    import pandas as pd

    adds_up = adds_up or {}
    if want["type"] == "none" or df.empty:
        return [], {}
    df = df.apply(pd.to_numeric, errors="coerce").astype(float).dropna(axis=1, how="all")
    df = df.loc[:, (df.fillna(0) != 0).any()]
    is_time = period in _FREQ
    running = False
    if is_time:
        df, running = _fill_time(df, period, adds_up)
    if len(df) < 2 or df.shape[1] == 0:
        return [], {"shown": False, "why": "গ্রাফ আঁকার মতো অন্তত দুটি মান নেই"}
    facts = _facts(df, is_time, adds_up)
    df, done, skipped = _calculate(df, want["calc"], is_time, adds_up)
    title = (want["title"] or title) + (f" — {', '.join(CALC_BN[c] for c in done)}" if done else "")
    notes = list(skipped)
    if running:
        notes.append(f"শেষ {_PERIOD_BN[period]}টি এখনো চলছে (অসম্পূর্ণ) — শেষেরটি কম দেখালে 'কমেছে' বলবে না, অসম্পূর্ণ বলো")
    blocks = []
    parts = [df] if "percent" in done or "change_pct" in done else _by_unit(df, units or {})
    for part in parts[:MAX_CHARTS]:
        kind = want["type"]
        if part.shape[1] > MAX_LINES:
            notes.append(f"{part.shape[1]}টির মধ্যে বড় {MAX_LINES}টি সিরিজ দেখানো হয়েছে")
            part = part[part.abs().max().nlargest(MAX_LINES).index]
        if kind in ("pie", "donut") and (is_time or overlap or cut or part.shape[1] > 1 or (part < 0).any().any()
                                         or not all(adds_up.get(c) for c in part.columns)):
            notes.append("পাই চার্ট শুধু এক মোটের ভাগ দেখাতে চলে — এখানে অন্য ধরনের গ্রাফ দেওয়া হয়েছে")
            kind = "auto"
        if kind in ("line", "area") and not is_time and not ordered:
            notes.append("লাইন শুধু সময় / ক্রম ধরে চলে — এখানে বার দেওয়া হয়েছে")
            kind = "auto"
        if kind == "auto":
            kind = "line" if is_time else "bar" if ordered or max(len(str(i)) for i in part.index) <= 8 and len(part) <= 8 else "hbar"
        if kind in ("pie", "donut"):
            s = part.iloc[:, 0].fillna(0).sort_values(ascending=False)
            if len(s) > MAX_SLICES:
                s = pd.concat([s.iloc[:MAX_SLICES - 1], pd.Series({OTHER: s.iloc[MAX_SLICES - 1:].sum()})])
            part = s.to_frame(part.columns[0])
        elif kind in ("bar", "hbar") and not is_time and not ordered and len(part) > MAX_BARS:
            notes.append(f"{len(part)}টির মধ্যে শীর্ষ {MAX_BARS}টি দেখানো হয়েছে")
            part = part.loc[~part.index.duplicated()].nlargest(MAX_BARS, part.columns[0])
        name = title if len(parts) == 1 else f"{title}: {', '.join(str(c) for c in part.columns)}"
        blocks.append(_block(name, kind, part))
    if len(parts) > MAX_CHARTS:
        notes.append(f"{len(parts) - MAX_CHARTS}টি হিসাবের গ্রাফ দেখানো হয়নি")
    if cut:
        notes.append(f"তালিকা লম্বা — শুধু সবচেয়ে নতুন {len(df)}টি {_PERIOD_BN[period]} দেখানো হয়েছে; পুরোটা চাইলে সপ্তাহ / মাস ধরে" if is_time
                     else "তালিকা লম্বা — গ্রাফে শুধু উপরের অংশ")
    return blocks, {"shown": True, "graphs": [f"{b['chart_type']}: {b['title']}" for b in blocks], "facts": facts, "notes": notes,
                    "tell": "গ্রাফ উত্তরের নিচে দেখানো হচ্ছে — উত্তরে এই facts দিয়ে গ্রাফটি বুঝিয়ে বলো; নতুন সংখ্যা বানাবে না"}


def from_analysis(a: dict, out: dict) -> tuple[list[dict], dict[str, Any]]:
    """Graph(s) of one data_analyze result."""
    want = spec(a.get("chart"))
    if want["type"] == "none":
        return [], {}
    if out.get("match") == "both":
        blocks, told = [], {}
        for key, name in (("all", "সব শর্ত মেলে"), ("any", "যেকোনো একটি শর্ত")):
            got, info = from_analysis({**a, "chart": {**want, "title": f"{want['title'] or 'বিশ্লেষণ'} ({name})"}}, out[key])
            blocks += got
            told[key] = info
        return blocks, told
    dims = _dims(a)
    then = a.get("then") if isinstance(a.get("then"), dict) else None
    first = (_dims(then) if then else dims) or [{}]
    # one bar per person / row id says nothing to a reader
    if want["type"] == "auto" and str(first[0].get("column") or "").split("->")[-1] in ("id", "customer_id", "guest_id", "contact_id"):
        return [], {}
    df = _frame(out)
    period = str(first[0].get("period") or "") if not then and len(dims) <= 2 else ""
    period = period if period in PERIODS else ""
    ops = [str((m if isinstance(m, dict) else {"op": m}).get("op") or "count").lower()
           for m in ((then or a).get("measures") or [(then or a).get("measure") or {"op": "count"}])]
    if out.get("table_rows"):
        adds_up = {c: ops[0] in _ADDS_UP for c in df.columns}
    else:
        adds_up = {n: op in _ADDS_UP for n, op in zip(out.get("then_measures") or out.get("measures") or [], ops)}
    units = {} if out.get("table_rows") else {n: "n" if op.startswith("count") else "%" if op == "rate" else n for n, op in
                                              zip(out.get("then_measures") or out.get("measures") or [], ops)}
    units["সংখ্যা"] = "n"
    has_topic = bool(a.get("topics"))
    by = out.get("then_by") or out.get("by") or [out.get("rows_by"), out.get("columns_by")]
    by = [by] if isinstance(by, str) else [b for b in by if b]
    table = str(out.get("table") or "").split(" ")[0]
    named = [_PERIOD_BN.get(str(d.get("period")), str(b).split("->")[-1]) for b, d in zip(by, [*(_dims(then) if then else dims), {}, {}, {}])]
    title = f"{_TABLE_BN.get(table, table)}: {' × '.join(named)} অনুযায়ী"
    return draw(df.rename(columns={"count": "সংখ্যা"}), want, title, period=period,
                ordered=bool(first[0].get("bands")) or period in ("weekday", "hour"),
                adds_up={("সংখ্যা" if k == "count" else k): v for k, v in adds_up.items()}, overlap=has_topic, units=units,
                cut=bool(out.get("groups_more") or (out.get("cut_groups") or {}).get("rows")))


def from_report(topic: str, data: dict, label: str, chart: Any) -> tuple[list[dict], dict[str, Any]]:
    """Graph(s) of one ready report (`analyze`)."""
    import pandas as pd

    want = spec(chart)
    blocks, told = [], {}
    for key, name, fields, title, adds_up in REPORTS.get(topic, []) if want["type"] != "none" else []:
        rows = [r for r in data.get(key) or [] if isinstance(r, dict)]
        df = pd.DataFrame([[r.get(f) for f, _ in fields] for r in rows], index=[str(r.get(name) or UNKNOWN) for r in rows],
                          columns=[n for _, n in fields])
        months = topic == "cohorts"
        got, info = draw(df, {**want, "title": ""}, f"{title} ({label})" if topic not in ("cohorts", "growth", "sla", "forecast") else title,
                         period="month" if months else "", ordered=topic in ("funnel", "growth", "overview", "weekly"), units={INBOX: "inbox"},
                         adds_up={n: adds_up for _, n in fields})
        if want["title"] and got and not blocks:  # the title asked for goes on the first graph only
            got[0]["title"] = want["title"]
        blocks += got
        if info:
            told[key] = info
    return blocks[:MAX_CHARTS], told
