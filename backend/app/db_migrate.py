"""Bring the database schema up to date before the API starts (`python -m app.db_migrate`).

* Existing database (has `alembic_version`) -> `alembic upgrade head`, as always.
* Brand-new, empty database -> the current schema is created from the models, the
  PostgreSQL-only objects that models cannot express (collations, trigram search,
  partial / covering indexes, BIGINT counters) are added by re-running the migrations
  that own them (they are idempotent), and the database is stamped at head.

  Replaying the whole chain on an empty database cannot work: revision 0001 creates
  the schema with `Base.metadata.create_all()`, i.e. today's models, so every later
  revision then tries to create tables and columns that already exist.
* Tables but no `alembic_version` (an installation from before migrations existed)
  -> stop with instructions instead of guessing.
"""
from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from . import models  # noqa: F401 - registers every table on Base.metadata
from .database import Base, engine

log = logging.getLogger("db_migrate")
ROOT = Path(__file__).resolve().parent.parent
VERSIONS = ROOT / "migrations" / "versions"

# Revisions whose upgrade() adds idempotent PostgreSQL objects (or default rows) that models
# cannot express (collations, raw-SQL indexes, pg_trgm, BIGINT sequences, default user fields),
# so they are safe on a fresh schema. New revisions that seed fresh installs must be added here.
INDEX_REVISIONS = (
    "20260929_0014_group_events_scale.py",
    "20260929_0015_bigint_counters.py",
    "20261001_0018_covering_indexes.py",
    "20261005_0019_perf_task_completed.py",
    "20261010_0020_group_scope.py",
    "20261014_0023_sheet_access.py",
    "20261113_0053_bn_natural_collation.py",
    # Seeds default NID / birth-certificate / passport profile fields; idempotent.
    "20261121_0061_default_user_identity_fields.py",
    # moves the AI tables into their own schema
    "20270117_0117_ai_schema.py",
    "20270118_0118_chat_schema.py",
    "20270119_0119_chat_summaries.py",
)


def _alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return cfg


def _unknown_db_revisions() -> list[str]:
    """Revisions stored in the database that are missing from migrations/versions."""
    known = {rev.revision for rev in ScriptDirectory.from_config(_alembic_config()).walk_revisions()}
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_heads()
    return [rev for rev in current if rev not in known]


def _load(filename: str):
    spec = importlib.util.spec_from_file_location(f"_rev_{filename[:-3]}", VERSIONS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_fresh() -> None:
    log.info("empty database: creating the current schema")
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            for filename in INDEX_REVISIONS:
                log.info("adding indexes from %s", filename)
                _load(filename).upgrade()
    command.stamp(_alembic_config(), "head")
    log.info("schema created and stamped at head")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [db_migrate] %(message)s")
    tables = set(sa.inspect(engine).get_table_names())
    if "alembic_version" in tables:
        unknown = _unknown_db_revisions()
        if unknown:
            log.error(
                "The database is at revision %s, which this code does not have (newest here: %s). "
                "It was migrated by a newer version of the app, or by another project that shares "
                "this database. Deploy the matching code, or point POSTGRES_DB at this project's own "
                "database. Do not downgrade it blindly: the newer data may be lost.",
                ", ".join(unknown), ScriptDirectory.from_config(_alembic_config()).get_current_head(),
            )
            return 1
        command.upgrade(_alembic_config(), "head")
        return 0
    if not tables:
        _create_fresh()
        return 0
    log.error(
        "The database has tables but no alembic_version: it was created before migrations existed. "
        "Back it up, then mark it once with `alembic stamp 20260810_0001` and run `alembic upgrade head` "
        "(see README: 'If you already have a database')."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
