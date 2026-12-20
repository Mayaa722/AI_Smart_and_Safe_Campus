"""Live updates over WebSockets.

/ws/campus  students and professors: campus alerts and "all clear"
/ws/safety  Security: every incident change. Clinic: medical requests only.

How a browser signs in on a socket: connect, then send {"type": "auth", "token": "..."}
as the FIRST message within WS_AUTH_TIMEOUT_SECONDS. A token in the URL is refused,
because URLs end up in logs and browser history. An open socket does NOT count as
user activity: the 30-minute timer is not reset, and every WS_SESSION_RECHECK_SECONDS
the server checks the session and closes the socket when it has expired.
"""
import asyncio
import logging
import uuid
from collections import defaultdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.core.models import Role, Website
from app.core.service import SessionInvalid, check_session
from app.database import SessionLocal
from app.safety import deliveries

logger = logging.getLogger(__name__)
POLICY_VIOLATION = 1008


class ConnectionManager:
    def __init__(self):
        # website -> user_id -> {socket: role}
        self._sockets: dict[Website, dict[uuid.UUID, dict[WebSocket, Role]]] = defaultdict(lambda: defaultdict(dict))

    def add(self, website: Website, user_id: uuid.UUID, role: Role, ws: WebSocket) -> None:
        self._sockets[website][user_id][ws] = role

    def remove(self, website: Website, user_id: uuid.UUID, ws: WebSocket) -> None:
        sockets = self._sockets[website].get(user_id, {})
        sockets.pop(ws, None)
        if not sockets:
            self._sockets[website].pop(user_id, None)

    def connected_users(self, website: Website) -> set[uuid.UUID]:
        return set(self._sockets[website])

    async def send_to_user(self, website: Website, user_id: uuid.UUID, message: dict) -> bool | None:
        """None = not connected. True = at least one of the user's sockets received it."""
        sockets = list(self._sockets[website].get(user_id, {}))
        if not sockets:
            return None
        sent = False
        for ws in sockets:
            try:
                await ws.send_json(jsonable_encoder(message))
                sent = True
            except Exception:  # a broken socket; it is removed when it disconnects
                logger.warning("Could not send to a socket of user %s", user_id)
        return sent

    async def send_to_roles(self, website: Website, roles: set[Role], message: dict) -> None:
        for user_id, sockets in list(self._sockets[website].items()):
            if any(role in roles for role in sockets.values()):
                await self.send_to_user(website, user_id, message)


manager = ConnectionManager()
_loop: asyncio.AbstractEventLoop | None = None


def set_loop(loop: asyncio.AbstractEventLoop | None) -> None:
    global _loop
    _loop = loop


def publish(coroutine) -> None:
    """Runs a send in the background from normal (non-async) code. Does nothing when
    the app is not running (for example in scripts)."""
    if _loop is None or _loop.is_closed():
        coroutine.close()
        return
    asyncio.run_coroutine_threadsafe(coroutine, _loop)


# ---------- what gets sent ----------

async def to_security(event: str, payload: dict) -> None:
    await manager.send_to_roles(Website.SAFETY, {Role.SECURITY}, {"type": event, "data": payload})


async def to_security_and_clinic(event: str, payload: dict) -> None:
    await manager.send_to_roles(Website.SAFETY, {Role.SECURITY, Role.CLINIC}, {"type": event, "data": payload})


async def all_clear(user_ids: list[uuid.UUID], payload: dict) -> None:
    for user_id in user_ids:
        await manager.send_to_user(Website.CAMPUS, user_id, {"type": "ALL_CLEAR", "data": payload})


async def push_pending(user_id: uuid.UUID | None = None) -> None:
    """Sends PENDING campus alerts to connected users (one user, or everyone connected)."""
    connected = manager.connected_users(Website.CAMPUS)
    targets = [user_id] if user_id is not None and user_id in connected else (
        [] if user_id is not None else list(connected))
    for alert_id, uid, payload in await run_in_threadpool(deliveries.pending_for, targets):
        sent = await manager.send_to_user(Website.CAMPUS, uid, {"type": "ALERT", "data": payload})
        if sent is None:
            continue  # went offline: stays PENDING, no attempt counted
        await run_in_threadpool(deliveries.record_attempt, alert_id, uid, sent)


# ---------- the sockets ----------

ws_router = APIRouter()
SOCKET_ROLES = {
    Website.CAMPUS: {Role.STUDENT, Role.PROFESSOR, Role.THERAPIST},
    Website.SAFETY: {Role.SECURITY, Role.CLINIC},
}


def _peek(token: str | None, website: Website) -> tuple[uuid.UUID, Role] | None:
    """Checks a session without counting it as activity."""
    if not token:
        return None
    with SessionLocal() as db:
        try:
            session = check_session(db, token, touch=False)
        except SessionInvalid:
            return None
        role = Role(session.role)
        if session.website != website.value or role not in SOCKET_ROLES[website]:
            return None
        return session.user_id, role


async def _serve(ws: WebSocket, website: Website) -> None:
    await ws.accept()
    if ws.query_params:
        await ws.close(POLICY_VIOLATION, "Send the token in the first message, never in the URL")
        return
    try:
        first = await asyncio.wait_for(ws.receive_json(), settings.ws_auth_timeout_seconds)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError):
        await _close(ws, "Sign in with the first message")
        return
    token = first.get("token") if isinstance(first, dict) and first.get("type") == "auth" else None
    who = await run_in_threadpool(_peek, token, website)
    if who is None:
        await _close(ws, "Not signed in")
        return

    user_id, role = who
    manager.add(website, user_id, role, ws)
    try:
        await ws.send_json({"type": "READY"})
        if website == Website.CAMPUS:
            await push_pending(user_id)
        while True:
            try:
                await asyncio.wait_for(ws.receive_text(), settings.ws_session_recheck_seconds)
            except asyncio.TimeoutError:
                if await run_in_threadpool(_peek, token, website) is None:
                    await ws.send_json({"type": "SESSION_EXPIRED"})
                    await _close(ws, "Session expired")
                    return
    except WebSocketDisconnect:
        pass
    finally:
        manager.remove(website, user_id, ws)


async def _close(ws: WebSocket, reason: str) -> None:
    try:
        await ws.close(POLICY_VIOLATION, reason)
    except RuntimeError:
        pass  # already closed


@ws_router.websocket("/ws/campus")
async def campus_socket(ws: WebSocket):
    await _serve(ws, Website.CAMPUS)


@ws_router.websocket("/ws/safety")
async def safety_socket(ws: WebSocket):
    await _serve(ws, Website.SAFETY)
