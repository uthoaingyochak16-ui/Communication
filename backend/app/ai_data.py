"""Carry the AI's training to another installation as ONE file (user, 23 Dec 2026).

The person's way is the page AI এজেন্ট → AI-কে শেখানো → ট্রেন ডেটা (routers/ai_training.py). The same by command:

    python -m app.ai_data export FILE         writes the AI's data (FILE = something.jsonl.gz)
    python -m app.ai_data import FILE         only shows what would change
    python -m app.ai_data import FILE --yes   REPLACES this installation's AI data with the file; the data that was here
                                              is first written to FILE.before-<time>.gz (import that file to go back)

In the file: Q&A, files, variables, sheets, topic documents, lessons / skills / rules / memory, their history and the
SETTINGS below. Never in it: guests, chats, users, AI keys, tokens, and the auto-reply switches (social_automation,
social_post_ai) - importing must not make a server start answering guests.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import sys

import sqlalchemy as sa

from . import models
from .database import engine

# parents before children (foreign keys)
TABLES = [m.__table__ for m in (models.SocialKnowledgeFile, models.SocialQA, models.KnowledgeVariable,
                                models.KnowledgeSheet, models.KnowledgeSheetRow, models.AiLesson, models.KnowledgeChange)]
SETTINGS = ("social_ai_agent", "ai_learning_settings", "ai_agent_access", "ai_instructions_one_place", "topic_docs",
            "topic_docs_state", "knowledge_builder", "knowledge_builder_drafts", "video_library", "video_library_state",
            "program_sheet_source", "program_type_sheets_known", "social_lead_requirements",
            # what the shipped sheets / Q&A already loaded: without it they would be added a second time
            "builtin_data_state", "builtin_data_settings", "builtin_qa_seed", "builtin_content_seed", "builtin_teach_seed",
            "permanent_sheets_retired", "content_sheet_retired")
_settings = models.AppSetting.__table__


def _revision(conn) -> str | None:
    if not sa.inspect(conn).has_table("alembic_version"):
        return None
    return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()


def export(conn, path: str, slim: bool = False) -> dict[str, int]:
    """slim: no change history and no rows of deleted sheets (they are half of the file and never used by the AI)."""
    counts = {}
    sheets = models.KnowledgeSheet.__table__
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        def line(value) -> None:
            fh.write(json.dumps(value, ensure_ascii=False, default=lambda v: v.isoformat()) + "\n")

        line({"format": 1, "revision": _revision(conn), "made_at": models.bd_now()})
        for table in TABLES:
            counts[table.name] = 0
            if slim and table.name == "knowledge_changes":
                continue
            query = sa.select(table).order_by(table.c.id)
            if slim and table.name == "knowledge_sheet_rows":
                query = query.where(table.c.sheet_id.in_(sa.select(sheets.c.id).where(sheets.c.deleted_at.is_(None))))
            for row in conn.execute(query).mappings():
                line({"t": table.name, "r": dict(row)})
                counts[table.name] += 1
        rows = conn.execute(sa.select(_settings.c.key, _settings.c.label, _settings.c.category, _settings.c.value)
                            .where(_settings.c.key.in_(SETTINGS), _settings.c.is_secret.is_(False))).mappings().all()
        for row in rows:
            line({"t": "app_settings", "r": dict(row)})
        counts["app_settings"] = len(rows)
        line({"end": counts})
    return counts


def read(path: str) -> tuple[dict, dict[str, list[dict]]]:
    data: dict[str, list[dict]] = {t.name: [] for t in TABLES} | {"app_settings": []}
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        head = json.loads(fh.readline())
        if head.get("format") != 1:
            raise SystemExit("This is not an AI data file.")
        end = None
        for raw in fh:
            item = json.loads(raw)
            if "end" in item:
                end = item["end"]
            else:
                data[item["t"]].append(item["r"])
    if end != {name: len(rows) for name, rows in data.items()}:
        raise SystemExit("The file is incomplete (cut off while copying?). Nothing was changed.")
    return head, data


def _value(column, value):
    if value is None:
        return None
    if isinstance(column.type, sa.DateTime):
        return dt.datetime.fromisoformat(value)
    if isinstance(column.type, sa.Date):
        return dt.date.fromisoformat(value)
    return value


def load(conn, head: dict, data: dict[str, list[dict]]) -> None:
    """Replace this installation's AI data, all or nothing (the caller's transaction)."""
    check_revision(conn, head)
    pg = conn.dialect.name == "postgresql"
    if pg:
        conn.execute(sa.text("SET LOCAL statement_timeout = 0"))
        conn.execute(sa.text("LOCK TABLE " + ", ".join(t.name for t in TABLES) + " IN EXCLUSIVE MODE"))
    users = set(conn.execute(sa.select(models.User.__table__.c.id)).scalars())
    # these point at entries by number, and the numbers now mean other entries (the vectors are made again by the job)
    conn.execute(sa.update(models.AiUnanswered.__table__).values(qa_id=None, lesson_id=None))
    conn.execute(sa.delete(models.AiEmbedding.__table__))
    for table in reversed(TABLES):
        conn.execute(sa.delete(table))
    for table in TABLES:
        people = {c.name for c in table.c if any(fk.target_fullname == "users.id" for fk in c.foreign_keys)}
        # a file from an older version lacks the newer columns: they keep the database's default
        columns = [c for c in table.c if data[table.name] and c.name in data[table.name][0]]
        rows = [{c.name: _value(c, row[c.name]) for c in columns} for row in data[table.name]]
        for row in rows:
            for name in people:
                if row.get(name) not in users:  # a person who has no account here
                    row[name] = None
            if "source_log_id" in row:
                row["source_log_id"] = None  # the other installation's chat log
        # a plain copy of the table: no Python defaults, and None in a JSON column = SQL NULL
        plain = sa.table(table.name, *[sa.column(c.name, sa.JSON(none_as_null=True) if isinstance(c.type, sa.JSON) else c.type)
                                       for c in columns])
        for i in range(0, len(rows), 1000):
            conn.execute(plain.insert(), rows[i:i + 1000])
        if pg:
            conn.execute(sa.text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                                 f"(SELECT COALESCE(MAX(id), 0) + 1 FROM {table.name}), false)"))
    # without its state the search engine reads everything again (it otherwise sends only rows with a new date)
    conn.execute(sa.delete(_settings).where(_settings.c.key.in_(SETTINGS + ("meili_index_state",))))
    for row in data["app_settings"]:
        if row["key"] in SETTINGS:
            conn.execute(_settings.insert().values(**row, is_secret=False))


def check_revision(conn, head: dict) -> None:
    """A file from an older version is fine; one from a version this code does not know is not."""
    from pathlib import Path

    from alembic.script import ScriptDirectory

    known = {r.revision for r in ScriptDirectory(Path(__file__).parent.parent / "migrations").walk_revisions()}
    if head["revision"] != _revision(conn) and head["revision"] not in known:
        raise SystemExit(f"The file is from database version {head['revision']}, which this code does not know. "
                         "Update this installation first. Nothing was changed.")


def compare(conn, data: dict[str, list[dict]]) -> dict[str, dict[str, int]]:
    return {t.name: {"now": conn.execute(sa.select(sa.func.count()).select_from(t)).scalar(), "file": len(data[t.name])}
            for t in TABLES}


def replace(head: dict, data: dict[str, list[dict]], before: str) -> None:
    """Save the AI data that is here to `before`, then replace it; one transaction."""
    with engine.begin() as conn:
        check_revision(conn, head)
        if conn.dialect.name == "postgresql":
            conn.execute(sa.text("SET LOCAL statement_timeout = 0"))
        export(conn, before)
        load(conn, head, data)


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("export", "import") or set(argv[2:]) - {"--yes"}:
        print(__doc__)
        return 2
    path = argv[1]
    if argv[0] == "export":
        with engine.connect() as conn:
            counts = export(conn, path)
        print(f"Written: {path}")
        for name, n in counts.items():
            print(f"  {name}: {n}")
        return 0
    head, data = read(path)
    with engine.connect() as conn:
        print(f"File made at {head['made_at']}. Rows here now -> after the import:")
        for name, n in compare(conn, data).items():
            print(f"  {name}: {n['now']} -> {n['file']}")
    if "--yes" not in argv:
        print("Nothing was changed. Run again with --yes to REPLACE the AI data here.")
        return 0
    before = f"{path}.before-{models.bd_now():%Y%m%d-%H%M%S}.gz"
    replace(head, data, before)
    print(f"Done. The AI data that was here before: {before}\nCopy that file out, then restart the backend.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
