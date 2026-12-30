from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import call_live_text
from ..auth import get_user_from_token, is_reviewer
from ..database import SessionLocal
from ..realtime import manager, utc_iso

router = APIRouter(tags=["realtime"])


@router.websocket("/api/ws/call-live")
async def call_live_socket(websocket: WebSocket, token: str = "", record: int = 0):
    """The words of this person's own running browser call (off by default, call settings)."""
    await call_live_text.run(websocket, token, record)


@router.websocket("/api/ws")
async def realtime_socket(
    websocket: WebSocket,
    token: str | None = None,
    public: bool = False,
):
    is_public = public and not token
    if is_public:
        # Public event pages receive metadata-only data_update messages. They do
        # not participate in staff presence and cannot send application data.
        user_id = f"public:{uuid4()}"
    else:
        if not token:
            await websocket.accept()
            await websocket.close(code=4401, reason="Missing token")
            return
        db = SessionLocal()
        try:
            user = get_user_from_token(token, db)
            is_public = is_reviewer(user)  # Meta's App Review account: metadata only, no staff presence
            user_id = f"public:{uuid4()}" if is_public else str(user.id)
        except Exception:
            # Accept first so the browser receives an application close code.
            # Rejecting before accept is surfaced as a noisy HTTP 403 handshake.
            await websocket.accept()
            await websocket.close(code=4401, reason="Invalid token")
            return
        finally:
            db.close()

    became_online = await manager.connect(user_id, websocket)
    try:
        if not is_public:
            await manager.send_personal(
                websocket,
                {
                    "type": "presence_snapshot",
                    "online_user_ids": [
                        value
                        for value in await manager.online_user_ids()
                        if not value.startswith("public:")
                    ],
                    "timestamp": utc_iso(),
                },
            )
        if became_online and not is_public:
            await manager.broadcast(
                {
                    "type": "status_change",
                    "user_id": user_id,
                    "status": "online",
                    "timestamp": utc_iso(),
                }
            )

        while True:
            message = await websocket.receive_json()
            if message.get("type") == "ping":
                await manager.send_personal(
                    websocket,
                    {"type": "pong", "timestamp": utc_iso()},
                )
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if await manager.disconnect(user_id, websocket) and not is_public:
            await manager.broadcast(
                {
                    "type": "status_change",
                    "user_id": user_id,
                    "status": "offline",
                    "timestamp": utc_iso(),
                }
            )
