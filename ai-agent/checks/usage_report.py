"""Run INSIDE the hermes container: the last sessions with model + token counts, from Hermes' own state.db.

    Get-Content ai-agent\\checks\\usage_report.py | docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent exec -T hermes python3 -

The column names of state.db are not documented exactly, so they are read from the table itself.
"""
import sqlite3

db = sqlite3.connect("file:/opt/data/state.db?mode=ro", uri=True)
tables = [r[0] for r in db.execute("select name from sqlite_master where type='table'")]
print("tables:", ", ".join(tables))
for table in ("sessions", "session_model_usage"):
    if table not in tables:
        continue
    cols = [r[1] for r in db.execute(f"pragma table_info({table})")]
    wanted = [c for c in cols if any(w in c.lower() for w in ("id", "model", "token", "cost", "start", "created", "source"))]
    print(f"\n== {table} ({', '.join(wanted)})")
    order = "rowid desc"
    for row in db.execute(f"select {', '.join(wanted)} from {table} order by {order} limit 10"):
        print("  ", dict(zip(wanted, row)))
