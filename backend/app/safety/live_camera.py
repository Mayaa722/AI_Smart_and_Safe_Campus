"""Live browser camera (step 2C):  /ws/safety/camera

browser  --frames-->  backend  --frames-->  Safety AI service
browser  <--boxes---  backend  <--boxes---  Safety AI service
                      backend  <--detections (POST /internal/detections)

1. The browser connects and sends {"type": "auth", "token": "...", "camera_id": "..."} first.
   Only Security may use it, and never with the token in the URL.
2. After {"type": "READY"} it sends JPEG frames as binary messages.
3. Each checked frame is answered with {"type": "BOXES", "frame": n, ...}. n is the number of
   the frame on this connection, starting at 1.

No lag: only the NEWEST waiting frame is kept. If the model is slow, older frames are dropped.
One person at a time can use a camera. Sending frames is not user activity: the session is
checked regularly and the camera stops when it has expired or the user signed out.
"""
import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from websockets.asyncio.client import connect

from app.config import settings
from app.core.models import Role, Website
from app.core.service import audit
from app.database import SessionLocal
from app.safety import clips, live
from app.safety.models import Camera

logger = logging.getLogger(__name__)
camera_router = APIRouter()
JPEG_START = b"\xff\xd8\xff"
SERVICE_PROBLEM = "The Safety AI service is not available. Try again in a moment."

# camera_id -> user_id of the person using it now (one backend process)
_in_use: dict[uuid.UUID, uuid.UUID] = {}


class ServiceLink:
    """The open connection to the Safety AI service for one camera."""

    def __init__(self, socket):
        self.socket = socket

    async def check(self, frame: bytes) -> dict:
        await self.socket.send(frame)
        return json.loads(await self.socket.recv())


@asynccontextmanager
async def service_link(camera_id: uuid.UUID):
    url = settings.safety_service_url.rstrip("/").replace("http", "ws", 1) + f"/live/{camera_id}"
    async with connect(url, additional_headers={"X-Service-Key": settings.safety_service_key},
                       open_timeout=5, max_size=1_000_000) as socket:
        yield ServiceLink(socket)


class NewestFrame:
    """Holds only the newest frame; a frame nobody took in time is dropped."""

    def __init__(self):
        self.number, self.dropped = 0, 0
        self._frame: bytes | None = None
        self._ready = asyncio.Event()

    def put(self, frame: bytes) -> None:
        self.number += 1
        if self._frame is not None:
            self.dropped += 1
        self._frame = frame
        self._ready.set()

    async def take(self) -> tuple[int, bytes]:
        await self._ready.wait()
        self._ready.clear()
        frame, self._frame = self._frame, None
        return self.number, frame


def _camera_exists(camera_id: uuid.UUID) -> bool:
    with SessionLocal() as db:
        return db.get(Camera, camera_id) is not None


def _audit(action: str, user_id: uuid.UUID, camera_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        audit(db, action, performed_by=user_id, entity_type="camera", entity_id=camera_id)
        db.commit()


def _problem_with(frame: bytes) -> str | None:
    if len(frame) > settings.live_max_frame_kb * 1024:
        return f"The frame is larger than {settings.live_max_frame_kb} KB"
    if not frame.startswith(JPEG_START):
        return "Frames must be JPEG images"
    return None


async def _read_frames(ws: WebSocket, newest: NewestFrame, memory: clips.CameraMemory) -> None:
    """Ends when the browser disconnects."""
    while True:
        message = await ws.receive()
        if message["type"] == "websocket.disconnect":
            return
        frame = message.get("bytes")
        problem = _problem_with(frame) if frame is not None else "Send frames as binary JPEG messages"
        if problem:
            await ws.send_json({"type": "ERROR", "detail": problem})
        else:
            newest.put(frame)
            memory.add(frame)


async def _check_frames(ws: WebSocket, newest: NewestFrame, link, memory: clips.CameraMemory) -> None:
    """Sends the newest frame to the model, waits for its boxes, then takes the next one."""
    shortest_gap = 1 / settings.live_max_fps
    while True:
        number, frame = await newest.take()
        started = time.monotonic()
        answer = await asyncio.wait_for(link.check(frame), settings.live_service_timeout_seconds)
        if "error" in answer:
            await ws.send_json({"type": "ERROR", "detail": answer["error"]})
        else:
            memory.saw(frame, answer)
            await ws.send_json({"type": "BOXES", "frame": number, "dropped": newest.dropped, **answer})
        await asyncio.sleep(max(0.0, shortest_gap - (time.monotonic() - started)))


async def _watch_session(token: str) -> None:
    """Ends when the session is no longer valid."""
    while True:
        await asyncio.sleep(settings.ws_session_recheck_seconds)
        if await run_in_threadpool(live._peek, token, Website.SAFETY) is None:
            return


async def _refuse(ws: WebSocket, reason: str) -> None:
    await ws.send_json({"type": "ERROR", "detail": reason})
    await live._close(ws, reason)


@camera_router.websocket("/ws/safety/camera")
async def camera_socket(ws: WebSocket):
    await ws.accept()
    if ws.query_params:
        await ws.close(live.POLICY_VIOLATION, "Send the token in the first message, never in the URL")
        return
    try:
        first = await asyncio.wait_for(ws.receive_json(), settings.ws_auth_timeout_seconds)
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError, KeyError):
        await live._close(ws, "Sign in with the first message")
        return
    token = first.get("token") if isinstance(first, dict) and first.get("type") == "auth" else None
    who = await run_in_threadpool(live._peek, token, Website.SAFETY) if isinstance(token, str) else None
    if who is None or who[1] != Role.SECURITY:
        await live._close(ws, "Only signed-in Security staff can use the camera")
        return
    user_id = who[0]
    try:
        camera_id = uuid.UUID(str(first.get("camera_id")))
    except ValueError:
        camera_id = None
    if camera_id is None or not await run_in_threadpool(_camera_exists, camera_id):
        await _refuse(ws, "Unknown camera")
        return
    if camera_id in _in_use:
        await _refuse(ws, "This camera is already being used by another Security user. Try again later.")
        return

    _in_use[camera_id] = user_id  # no "await" since the check above, so two users cannot both pass
    try:
        await _stream(ws, token, user_id, camera_id)
    finally:
        _in_use.pop(camera_id, None)


async def _stream(ws: WebSocket, token: str, user_id: uuid.UUID, camera_id: uuid.UUID) -> None:
    tasks: list[asyncio.Task] = []
    started = False
    memory = clips.open_camera(camera_id)
    try:
        async with service_link(camera_id) as link:
            await run_in_threadpool(_audit, "LIVE_CAMERA_STARTED", user_id, camera_id)
            started = True
            await ws.send_json({"type": "READY", "max_fps": settings.live_max_fps})
            newest = NewestFrame()
            reading = asyncio.create_task(_read_frames(ws, newest, memory))
            checking = asyncio.create_task(_check_frames(ws, newest, link, memory))
            session = asyncio.create_task(_watch_session(token))
            tasks = [reading, checking, session]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if reading in done:
                return  # the browser closed the camera
            if session in done:
                session.result()
                await ws.send_json({"type": "SESSION_EXPIRED"})
                await live._close(ws, "Session expired")
                return
            checking.result()  # raises the problem with the service
    except WebSocketDisconnect:
        pass
    except Exception as error:
        logger.warning("Live camera %s stopped: %s", camera_id, type(error).__name__)
        try:
            await ws.send_json({"type": "ERROR", "detail": SERVICE_PROBLEM})
            await ws.close(1011, SERVICE_PROBLEM)
        except (RuntimeError, WebSocketDisconnect):
            pass  # the browser is already gone
    finally:
        # Shielded: also when the server cuts this connection off, the tasks end and the stop is logged.
        with anyio.CancelScope(shield=True):
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            memory.stop()
            asyncio.get_running_loop().call_later(clips.KEEP_AFTER_STOP, clips.forget, camera_id, memory)
            if started:
                await run_in_threadpool(_audit, "LIVE_CAMERA_STOPPED", user_id, camera_id)
