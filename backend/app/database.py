import json

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import settings

database_url = settings.database_url
if database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql+psycopg2://"):
    database_url = database_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)

# the AI's training data lives in the schema "ai" (migration 0117), chat history in "chat" (0118), the rest in public
SEARCH_PATH = "public,ai,chat"

engine_kwargs = {"pool_pre_ping": True}
if database_url.startswith("postgresql"):
    # statement_timeout: a runaway query is cancelled instead of hanging a worker
    engine_kwargs["connect_args"] = {
        "prepare_threshold": None,
        # timezone: every stored time is Dhaka local (models.bd_now); an aware
        # value (…+06:00 / …Z) is converted to Dhaka time instead of UTC
        "options": f"-c statement_timeout={int(settings.db_statement_timeout_ms)} -c timezone=Asia/Dhaka -c search_path={SEARCH_PATH}",
    }
    engine_kwargs.update(
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=30,
        pool_recycle=1800,
    )

elif database_url.startswith("sqlite") and ":memory:" not in database_url:
    # local / single-server SQLite: the same pool size as PostgreSQL (the default
    # 5 + 10 connections time out with ~100 users at once) and a lock wait
    # instead of an instant "database is locked"
    engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine_kwargs.update(pool_size=settings.db_pool_size, max_overflow=settings.db_max_overflow, pool_timeout=30)

# JSON columns keep Bangla as real UTF-8 (not \u09xx escapes), so a search on
# the JSON text finds Bangla names (see search_text.json_text_match).
engine_kwargs["json_serializer"] = lambda value: json.dumps(value, ensure_ascii=False)

engine = create_engine(database_url, **engine_kwargs)

if engine.dialect.name == "sqlite":
    from sqlalchemy import event as _sqlite_event

    @_sqlite_event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record) -> None:
        # WAL: readers never wait for a writer (many users reading while one saves)
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

from .realtime import install_session_listeners

install_session_listeners()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


from sqlalchemy import event as _sa_event


@_sa_event.listens_for(SessionLocal, "after_commit")
def _clear_request_memos(session) -> None:
    # permission / group-scope memos are per request; a commit may change them
    session.info.pop("qf_perm_memo", None)
    session.info.pop("qf_scope_memo", None)


def name_sort(column):
    """A to Z for names, Bangla and English alike: the ICU collation bn_natural
    (অ…হ, then A…Z ignoring case, "কোর্স 3" before "কোর্স 11") on PostgreSQL —
    made by migration 0053; case-insensitive on SQLite (tests / dev)."""
    return column.collate("bn_natural" if engine.dialect.name == "postgresql" else "NOCASE")
