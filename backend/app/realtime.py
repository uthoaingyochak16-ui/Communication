import asyncio
import json
import logging
import queue
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

PUBLIC_REALTIME_RESOURCES = {"projects", "registrations", "form_fields"}

IGNORED_TABLES = {
    "chat_messages",
    "chat_conversations",
    "group_messages",
    "group_message_reads",
    "broadcast_messages",
    "broadcast_message_reads",
    "social_messages",
    "social_contacts",
    "executive_sessions",
    "executive_activity_logs",
    "agent_audit_log",
    "agent_conversations",
    "stats_cache",  # written on every dashboard load; no page shows it
    "nav_seen",  # "last opened" marks for the side-menu numbers, written on every visit
}


# Internal bookkeeping touched by bulk statements (queue locks, expiry
# cleanup): no page shows these, and every data_update makes open pages refetch.
BULK_IGNORED_TABLES = IGNORED_TABLES | {"email_outbox", "revoked_tokens", "rate_limit_hits"}


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, user_id: str, websocket: WebSocket) -> bool:
        await websocket.accept()
        async with self._lock:
            became_online = not self._connections[user_id]
            self._connections[user_id].add(websocket)
        return became_online

    async def disconnect(self, user_id: str, websocket: WebSocket) -> bool:
        async with self._lock:
            connections = self._connections.get(user_id)
            if not connections:
                return False
            connections.discard(websocket)
            if connections:
                return False
            self._connections.pop(user_id, None)
            return True

    def online_user_ids_sync(self) -> set[str]:
        """Snapshot for sync endpoints (directory 'online' dot)."""
        return set(self._connections)

    async def online_user_ids(self) -> list[str]:
        async with self._lock:
            return list(self._connections)

    async def send_personal(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        await websocket.send_json(message)

    async def broadcast(self, message: dict[str, Any]) -> None:
        # Messages carrying target_user_ids (chat) go only to those users.
        only = message.get("target_user_ids")
        if only is not None:
            only = {str(u) for u in only}
            message = {k: v for k, v in message.items() if k != "target_user_ids"}

        async with self._lock:
            targets = [
                (user_id, websocket)
                for user_id, connections in self._connections.items()
                if only is None or user_id in only
                for websocket in connections
            ]

        failed: list[tuple[str, WebSocket]] = []
        for user_id, websocket in targets:
            outgoing = message
            if user_id.startswith("public:"):
                if (
                    message.get("type") == "sync_required"
                ):
                    outgoing = {"type": "sync_required"}
                elif (
                    message.get("type") != "data_update"
                    or message.get("resource") not in PUBLIC_REALTIME_RESOURCES
                ):
                    continue
                else:
                    outgoing = {
                        "type": "data_update",
                        "resource": message["resource"],
                        "timestamp": message.get("timestamp", utc_iso()),
                    }
            try:
                await websocket.send_json(outgoing)
            except Exception:
                failed.append((user_id, websocket))

        newly_offline: list[str] = []
        for user_id, websocket in failed:
            if await self.disconnect(user_id, websocket):
                newly_offline.append(user_id)

        for user_id in newly_offline:
            await self.broadcast(
                {
                    "type": "status_change",
                    "user_id": user_id,
                    "status": "offline",
                    "timestamp": utc_iso(),
                }
            )


class RealtimeBroker:
    def __init__(self, connection_manager: ConnectionManager) -> None:
        self.manager = connection_manager
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue[dict[str, Any]] | None = None
        self.worker: asyncio.Task | None = None
        self._resync_pending = False

    async def start(self) -> None:
        if self.worker and not self.worker.done():
            return
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue(maxsize=10_000)
        self.worker = asyncio.create_task(self._run(), name="realtime-broadcast-worker")
        _fanout.start(self)

    async def stop(self) -> None:
        worker = self.worker
        self.worker = None
        if worker:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
        self.loop = None
        self.queue = None

    async def _run(self) -> None:
        assert self.queue is not None
        while True:
            message = await self.queue.get()
            try:
                await self.manager.broadcast(message)
            except Exception:
                logger.exception("Realtime broadcast failed")
            finally:
                self.queue.task_done()
            if self._resync_pending:
                self._resync_pending = False
                try:
                    await self.manager.broadcast({"type": "sync_required"})
                except Exception:
                    logger.exception("Realtime catch-up broadcast failed")

    def publish_from_sync(self, message: dict[str, Any], _remote: bool = False) -> None:
        if not self.loop or not self.queue or self.loop.is_closed():
            return
        if not _remote:
            _fanout.send(message)  # other API workers / servers get it via PostgreSQL

        def enqueue() -> None:
            assert self.queue is not None
            try:
                self.queue.put_nowait(message)
            except asyncio.QueueFull:
                self._resync_pending = True
                logger.warning("Realtime queue full; dropping %s event", message.get("resource"))

        self.loop.call_soon_threadsafe(enqueue)


class _PgFanout:
    """Cross-process realtime: with several API workers (WEB_CONCURRENCY) or
    several servers, a change saved by one process must reach websockets held
    by the others. PostgreSQL LISTEN/NOTIFY does it with no extra service.
    SQLite (tests/dev) = single process → disabled."""

    CHANNEL = "qf_realtime"

    def __init__(self) -> None:
        import uuid

        self.origin = uuid.uuid4().hex[:12]
        self.enabled = False
        self.outbox: "queue.Queue[str]" = queue.Queue(maxsize=20_000)
        self.broker: "RealtimeBroker | None" = None
        self._outbox_lock = threading.Lock()
        self._resync_pending = False

    def _dsn(self) -> str | None:
        from .database import engine

        if engine.dialect.name != "postgresql":
            return None
        return engine.url.set(drivername="postgresql").render_as_string(hide_password=False)

    def start(self, broker: "RealtimeBroker") -> None:
        if self.enabled:
            self.broker = broker
            return
        dsn = self._dsn()
        if not dsn:
            return
        self.enabled = True
        self.broker = broker
        threading.Thread(target=self._sender, args=(dsn,), name="rt-notify", daemon=True).start()
        threading.Thread(target=self._listener, args=(dsn,), name="rt-listen", daemon=True).start()

    def send(self, message: dict[str, Any]) -> None:
        if not self.enabled:
            return

        def encode(item: dict[str, Any]) -> str:
            return json.dumps({"o": self.origin, "m": item}, separators=(",", ":"), default=str)

        payload = encode(message)
        if len(payload.encode("utf-8")) > 7900:
            logger.warning("Realtime event too large for PostgreSQL NOTIFY; scheduling client catch-up")
            resync: dict[str, Any] = {"type": "sync_required"}
            targets = message.get("target_user_ids")
            if targets is not None:
                targeted_resync = {**resync, "target_user_ids": targets}
                if len(encode(targeted_resync).encode("utf-8")) <= 7900:
                    resync = targeted_resync
            message = resync
            payload = encode(message)
        if len(payload.encode("utf-8")) > 7900:
            logger.error("Realtime catch-up event exceeds PostgreSQL NOTIFY limit; dropping it")
            return

        with self._outbox_lock:
            try:
                self.outbox.put_nowait(payload)
            except queue.Full:
                self._resync_pending = True
                logger.warning("Realtime fan-out queue full; event dropped and catch-up scheduled")

    def _notify_pending_resync(self, conn: Any) -> None:
        with self._outbox_lock:
            if not self._resync_pending:
                return
            self._resync_pending = False
        payload = json.dumps(
            {"o": self.origin, "m": {"type": "sync_required"}},
            separators=(",", ":"),
        )
        conn.execute("SELECT pg_notify(%s, %s)", (self.CHANNEL, payload))

    def _sender(self, dsn: str) -> None:
        import psycopg

        while True:
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    self._notify_pending_resync(conn)
                    while True:
                        payload = self.outbox.get()
                        try:
                            conn.execute("SELECT pg_notify(%s, %s)", (self.CHANNEL, payload))
                        except Exception:
                            with self._outbox_lock:
                                self._resync_pending = True
                            raise
                        self._notify_pending_resync(conn)
            except Exception:  # reconnect after DB restarts
                with self._outbox_lock:
                    self._resync_pending = True
                logger.exception("realtime NOTIFY connection lost; retrying")
                time.sleep(3)

    def _listener(self, dsn: str) -> None:
        import psycopg

        while True:
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    conn.execute(f"LISTEN {self.CHANNEL}")
                    for note in conn.notifies():
                        try:
                            data = json.loads(note.payload)
                        except ValueError:
                            continue
                        if data.get("o") == self.origin or self.broker is None:
                            continue
                        self.broker.publish_from_sync(data.get("m") or {}, _remote=True)
            except Exception:
                logger.exception("realtime LISTEN connection lost; retrying")
                time.sleep(3)


_fanout = _PgFanout()
manager = ConnectionManager()
broker = RealtimeBroker(manager)
_listeners_installed = False


def _model_event(instance: Any, action: str) -> dict[str, Any] | None:
    mapper = inspect(instance).mapper
    table_name = mapper.local_table.name
    if table_name in IGNORED_TABLES:
        return None
    identity = inspect(instance).identity
    entity_id = str(identity[0]) if identity else str(getattr(instance, "id", "") or "")
    return {
        "type": "data_update",
        "resource": table_name,
        "action": action,
        "entity_id": entity_id,
        "timestamp": utc_iso(),
    }


def install_session_listeners() -> None:
    global _listeners_installed
    if _listeners_installed:
        return
    _listeners_installed = True

    @event.listens_for(Session, "before_flush")
    def capture_deletes(session: Session, _flush_context, _instances) -> None:
        pending = session.info.setdefault("realtime_events", {})
        for instance in session.deleted:
            message = _model_event(instance, "deleted")
            if message:
                pending[(message["resource"], message["entity_id"], "deleted")] = message

    @event.listens_for(Session, "after_flush")
    def capture_changes(session: Session, _flush_context) -> None:
        pending = session.info.setdefault("realtime_events", {})
        for instance in session.new:
            message = _model_event(instance, "created")
            if message:
                pending[(message["resource"], message["entity_id"], "created")] = message
        for instance in session.dirty:
            if not session.is_modified(instance, include_collections=False):
                continue
            message = _model_event(instance, "updated")
            if message:
                pending[(message["resource"], message["entity_id"], "updated")] = message

    @event.listens_for(Session, "do_orm_execute")
    def capture_bulk_statements(orm_execute_state) -> None:
        # query(...).update()/.delete() and update()/delete() statements skip the
        # per-object flush events above; announce the table so open pages still
        # refresh (payment status, seat counters, bulk reassignments …).
        if not (orm_execute_state.is_update or orm_execute_state.is_delete):
            return
        table = getattr(orm_execute_state.statement, "table", None)
        table_name = getattr(table, "name", None)
        if not table_name or table_name in BULK_IGNORED_TABLES:
            return
        action = "updated" if orm_execute_state.is_update else "deleted"
        pending = orm_execute_state.session.info.setdefault("realtime_events", {})
        pending[(table_name, "", action)] = {
            "type": "data_update",
            "resource": table_name,
            "action": action,
            "entity_id": "",
            "timestamp": utc_iso(),
        }

    @event.listens_for(Session, "after_commit")
    def publish_changes(session: Session) -> None:
        pending = session.info.pop("realtime_events", {})
        if pending:
            # cached Overview / workload numbers built on these tables are now stale
            from . import stats_cache
            stats_cache.invalidate_for_tables({m.get("resource") for m in pending.values()})
        for message in pending.values():
            broker.publish_from_sync(message)

    @event.listens_for(Session, "after_rollback")
    def discard_changes(session: Session) -> None:
        session.info.pop("realtime_events", None)
