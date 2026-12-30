"""MCP server for the Hermes agent — a thin, read-only bridge to the main app's tool API.

Every tool here only forwards to  POST {QF_BASE_URL}/api/hermes/tools/<name>  with the service token. The main app
decides what may be seen (the asking guest's own data only, the staff member's scope, ≤100 rows) and logs every call
(AI এজেন্ট → Hermes এজেন্ট → টুল কল). Nothing here talks to the database; there is no write / delete tool.

Identity: tools that need "who" take the conversation's `ticket` (signed by the main app and given in the system
prompt). The model cannot change whose data it gets: an edited ticket is refused, and no tool takes an id.

Transport: streamable HTTP on :8765/mcp, only on the internal network (no port published).
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

BASE = os.environ.get("QF_BASE_URL", "http://backend:8000").rstrip("/")
TOKEN = os.environ.get("QF_SERVICE_TOKEN", "")
MAX_ROWS = int(os.environ.get("MAX_ROWS", "100"))

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
log = logging.getLogger("qf-mcp")

mcp = FastMCP("quantum-foundation", host="0.0.0.0", port=8765)


def _call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    try:
        r = httpx.post(f"{BASE}/api/hermes/tools/{name}", json=args, timeout=30,
                       headers={"authorization": f"Bearer {TOKEN}"})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"error": r.text[:200]}
        status = "ok" if r.status_code == 200 else ("refused" if r.status_code in (401, 403, 404) else "error")
    except httpx.HTTPError as exc:
        data, status = {"error": f"main app unreachable: {type(exc).__name__}"}, "error"
    if isinstance(data.get("results"), list) and len(data["results"]) > MAX_ROWS:  # second guard (the app already cuts)
        data["results"], data["more"] = data["results"][:MAX_ROWS], True
    shown = {k: ("<ticket>" if k == "ticket" else v) for k, v in args.items()}
    log.info(json.dumps({"tool": name, "args": shown, "status": status,
                         "ms": int((time.monotonic() - started) * 1000)}, ensure_ascii=False))
    return data


@mcp.tool()
def search_knowledge(query: str, limit: int = 5) -> dict:
    """Search Quantum Foundation's own Q&A knowledge (programs, fees, registration steps, policies). Use FIRST for any
    general question. Every result has a `source` — mention it. Nothing found → do not guess; escalate_to_staff."""
    return _call("search_knowledge", {"query": query, "limit": limit})


@mcp.tool()
def search_programs(query: str = "", limit: int = 20) -> dict:
    """Upcoming published programs: name, date, time, place, fee (BDT, 0 = free) and the registration link.
    The ONLY source for dates, fees and venues. Past programs are not listed."""
    return _call("search_programs", {"query": query, "limit": limit})


@mcp.tool()
def get_my_registration(ticket: str, reg_id: str = "") -> dict:
    """The asking guest's OWN registrations and payment status (from this conversation). Pass the conversation's
    ticket exactly. If the guest gives a reference number (reg_id), pass it too. Never for anyone else."""
    return _call("get_my_registration", {"ticket": ticket, "reg_id": reg_id})


@mcp.tool()
def count_by_project(ticket: str, days: int = 0) -> dict:
    """Totals per program: registrations, payments paid / pending — only what the ticket's staff member may see.
    No personal data. days = only the last N days. Needs the staff (or report) ticket; a guest ticket is refused."""
    args: dict[str, Any] = {"ticket": ticket}
    if days:
        args["days"] = days
    return _call("count_by_project", args)


@mcp.tool()
def generate_report_data(ticket: str, date: str = "") -> dict:
    """All numbers of the daily report for a day (YYYY-MM-DD, empty = today). Numbers come from code — never change
    them. Needs the report ticket or a Super Admin's staff ticket."""
    args: dict[str, Any] = {"ticket": ticket}
    if date:
        args["date"] = date
    return _call("generate_report_data", args)


@mcp.tool()
def query_list(ticket: str, program: str = "", status: str = "active", days: int = 0, sort: str = "newest") -> dict:
    """Registrations as a list with FIXED columns (reg_id, name, program, registered_at, status, payment), at most 100
    rows; `more` = there are more. Needs the staff ticket; only the data that staff member may see."""
    args: dict[str, Any] = {"ticket": ticket, "program": program, "status": status, "sort": sort}
    if days:
        args["days"] = days
    return _call("query_list", args)


@mcp.tool()
def escalate_to_staff(ticket: str, reason: str, question: str = "") -> dict:
    """Hand the conversation to a staff member ("স্টাফ দরকার"): when not sure, refunds, discounts, complaints,
    payment problems. Pass the conversation's ticket, a short reason and the guest's question."""
    return _call("escalate_to_staff", {"ticket": ticket, "reason": reason, "question": question})


# ── everyday staff skills (the asking staff member's own data; read only) ──
@mcp.tool()
def my_day(ticket: str) -> dict:
    """The asking staff member's day: today's and overdue pending to-dos / follow-ups (id, guest, due, link), how many
    have no date, how many they finished today, and today's reminders. Needs the staff ticket."""
    return _call("my_day", {"ticket": ticket})


@mcp.tool()
def unread_summary(ticket: str) -> dict:
    """Unread counts of the asking staff member: notifications (+ the latest 3), chat, notices, Social Inbox — only
    the parts they may use. Needs the staff ticket."""
    return _call("unread_summary", {"ticket": ticket})


@mcp.tool()
def my_performance(ticket: str, period: str = "today") -> dict:
    """The asking staff member's own work: to-dos done, follow-ups set, communications, calls (received, minutes),
    registrations they entered, pending now. period: today | week (last 7 days) | month. Needs the staff ticket."""
    return _call("my_performance", {"ticket": ticket, "period": period})


@mcp.tool()
def guest_history(ticket: str, query: str) -> dict:
    """One guest's whole story by name / phone / e-mail: registrations (+ payments), last communications, follow-up
    form notes, follow-ups, open to-dos and the profile link. Only a guest this staff member may see; several matches
    → refused with the list (ask which one). Needs the staff ticket."""
    return _call("guest_history", {"ticket": ticket, "query": query})


@mcp.tool()
def daily_digest(ticket: str, date: str = "") -> dict:
    """What changed on one day (দৈনিক পরিবর্তন): counts of new / changed / deleted to-dos, guests, leads, programs,
    reports, users, settings, knowledge; who did the most; software updates (changed files); for a Super Admin also the
    foundation's numbers. date: YYYY-MM-DD, "today" (default) or "yesterday". Only the staff member's own scope (group
    admin: their group + global; others: their own changes). `text` is a ready Bangla summary. Needs the ticket."""
    return _call("daily_digest", {"ticket": ticket, "date": date})


if __name__ == "__main__":
    if not TOKEN:
        log.error("QF_SERVICE_TOKEN missing (root .env.config)")
        sys.exit(1)
    mcp.run(transport="streamable-http")
