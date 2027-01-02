"""Live browser camera (step 2C) with a fake Safety AI service: who may use it, one user at a
time, dropped frames, frame checks, session expiry, service problems and the dev test page."""
import asyncio
import json
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from starlette.websockets import WebSocketDisconnect
from websockets.sync.server import serve

from app.config import settings
from app.core.models import AuditLog, AuthSession, Role
from app.core.service import now
from app.safety import live_camera
from tests.conftest import JPEG, bearer, wait_until

URL = "/ws/safety/camera"
BOX = {"label": "fire", "confidence": 0.8, "x1": 1, "y1": 2, "x2": 30, "y2": 40}


class FakeService:
    """Stands in for the Safety AI service. clear() "go" to make the model slow."""

    def __init__(self):
        self.frames, self.cameras, self.closed = [], [], 0
        self.available, self.broken, self.answer = True, False, None
        self.go = threading.Event()
        self.go.set()

    @asynccontextmanager
    async def link(self, camera_id):
        if not self.available:
            raise ConnectionRefusedError("service down")
        self.cameras.append(camera_id)
        try:
            yield self
        finally:
            self.closed += 1

    async def check(self, frame):
        self.frames.append(frame)
        while not self.go.is_set():
            await asyncio.sleep(0.01)
        if self.broken:
            raise ConnectionResetError("service stopped")
        return self.answer or {"width": 640, "height": 480, "model_ms": 5, "boxes": [BOX]}


@pytest.fixture
def ai(monkeypatch):
    fake = FakeService()
    monkeypatch.setattr(live_camera, "service_link", fake.link)
    monkeypatch.setattr(settings, "live_max_fps", 1000)  # the tests do not wait between frames
    yield fake
    fake.go.set()


@pytest.fixture
def security(signed_in):
    return signed_in(Role.SECURITY)


def start(socket, token, camera_id):
    socket.send_json({"type": "auth", "token": token, "camera_id": str(camera_id)})
    return socket.receive_json()


def expect_closed(socket, code=1008):
    with pytest.raises(WebSocketDisconnect) as closed:
        socket.receive_json()
    assert closed.value.code == code
    return closed.value.reason


def _audits(db, action):
    db.expire_all()
    return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


# ---------- frames and boxes ----------

def test_security_sends_frames_and_gets_boxes(client, db, camera, security, ai):
    user, token = security
    with client.websocket_connect(URL) as socket:
        assert start(socket, token, camera.camera_id) == {"type": "READY", "max_fps": 1000}
        for number in (1, 2):
            socket.send_bytes(JPEG)
            assert socket.receive_json() == {"type": "BOXES", "frame": number, "dropped": 0, "width": 640,
                                             "height": 480, "model_ms": 5, "boxes": [BOX]}
    assert ai.frames == [JPEG, JPEG] and ai.cameras == [camera.camera_id]
    assert wait_until(lambda: _audits(db, "LIVE_CAMERA_STOPPED"))
    for action in ("LIVE_CAMERA_STARTED", "LIVE_CAMERA_STOPPED"):
        [row] = _audits(db, action)
        assert row.performed_by == user.user_id and row.entity_id == camera.camera_id
    assert ai.closed == 1


def test_the_violence_result_reaches_the_browser(client, camera, security, ai):
    violence = {"status": "CHECKING", "alarm": "POSSIBLE_VIOLENCE", "off_by_fire": False, "score": 0.6, "people": 2}
    ai.answer = {"width": 640, "height": 480, "model_ms": 5, "boxes": [], "violence": violence}
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        socket.send_bytes(JPEG)
        assert socket.receive_json()["violence"] == violence


def test_the_default_rate_is_enough_for_the_violence_model():
    assert type(settings).model_fields["live_max_fps"].default >= 7.5


def test_a_cut_off_connection_still_finishes_its_cleanup(client, db, camera, security, ai, monkeypatch):
    """The test client cancels the connection right after closing it, here in the middle of the cleanup."""
    @asynccontextmanager
    async def slow_to_close(camera_id):
        yield ai
        await asyncio.sleep(0.2)

    monkeypatch.setattr(live_camera, "service_link", slow_to_close)
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
    assert len(_audits(db, "LIVE_CAMERA_STOPPED")) == 1
    with client.websocket_connect(URL) as socket:  # and the camera is free again
        assert start(socket, security[1], camera.camera_id)["type"] == "READY"


def test_old_frames_are_dropped_when_the_model_is_slow(client, camera, security, ai):
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        ai.go.clear()
        socket.send_bytes(JPEG + b"1")
        assert wait_until(lambda: len(ai.frames) == 1)
        for n in (b"2", b"3", b"4", b"5"):
            socket.send_bytes(JPEG + n)
        socket.send_text("not a frame")  # its answer proves frames 2-5 have arrived
        assert socket.receive_json()["type"] == "ERROR"
        ai.go.set()
        assert socket.receive_json()["frame"] == 1
        newest = socket.receive_json()
        assert newest["frame"] == 5 and newest["dropped"] == 3
    assert ai.frames == [JPEG + b"1", JPEG + b"5"]


def test_frames_are_limited_per_second(client, camera, security, ai, monkeypatch):
    monkeypatch.setattr(settings, "live_max_fps", 10)
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        began = time.monotonic()
        for _ in range(4):
            socket.send_bytes(JPEG)
            socket.receive_json()
    assert time.monotonic() - began >= 0.28  # three waits of 0.1 s


@pytest.mark.parametrize("frame, message", [
    (b"\x89PNG\r\n\x1a\n" + b"0" * 20, "JPEG"), (b"", "JPEG"), (JPEG + b"0" * 2048, "larger than 1 KB")])
def test_bad_frames_are_refused_and_the_camera_goes_on(client, camera, security, ai, monkeypatch, frame, message):
    monkeypatch.setattr(settings, "live_max_frame_kb", 1)
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        socket.send_bytes(frame)
        answer = socket.receive_json()
        assert answer["type"] == "ERROR" and message in answer["detail"]
        socket.send_bytes(JPEG)
        assert socket.receive_json()["type"] == "BOXES"
    assert ai.frames == [JPEG]


def test_a_frame_the_service_cannot_read_gives_an_error(client, camera, security, ai):
    ai.answer = {"error": "This frame could not be read"}
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        socket.send_bytes(JPEG)
        assert socket.receive_json() == {"type": "ERROR", "detail": "This frame could not be read"}


# ---------- who may use it ----------

@pytest.mark.parametrize("role", [Role.CLINIC, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST])
def test_only_security_can_use_the_camera(client, camera, signed_in, ai, role):
    _, token = signed_in(role)
    with client.websocket_connect(URL) as socket:
        socket.send_json({"type": "auth", "token": token, "camera_id": str(camera.camera_id)})
        assert "Only signed-in Security" in expect_closed(socket)
    assert ai.cameras == []


@pytest.mark.parametrize("first", [{"type": "auth", "token": "wrong"}, {"type": "auth"}, {"type": "auth", "token": 5},
                                   {"token": "x"}, ["auth"]])
def test_a_bad_sign_in_is_refused(client, ai, first):
    with client.websocket_connect(URL) as socket:
        socket.send_json(first)
        expect_closed(socket)


def test_token_in_the_url_is_refused(client, camera, security, ai):
    with client.websocket_connect(f"{URL}?token={security[1]}") as socket:
        assert "never in the URL" in expect_closed(socket)


def test_no_sign_in_message_closes_the_socket(client, ai, monkeypatch):
    monkeypatch.setattr(settings, "ws_auth_timeout_seconds", 0.2)
    with client.websocket_connect(URL) as socket:
        expect_closed(socket)


@pytest.mark.parametrize("camera_id", [None, "nonsense", str(uuid.uuid4())])
def test_unknown_camera_is_refused(client, security, ai, camera_id):
    with client.websocket_connect(URL) as socket:
        assert start(socket, security[1], camera_id) == {"type": "ERROR", "detail": "Unknown camera"}
        expect_closed(socket)


# ---------- one user at a time ----------

def test_second_user_is_refused_until_the_first_one_stops(client, camera, signed_in, security, ai):
    _, second = signed_in(Role.SECURITY)
    with client.websocket_connect(URL) as first_socket:
        start(first_socket, security[1], camera.camera_id)
        with client.websocket_connect(URL) as socket:
            answer = start(socket, second, camera.camera_id)
            assert answer["type"] == "ERROR" and "already being used" in answer["detail"]
            expect_closed(socket)
        first_socket.send_bytes(JPEG)  # the first user is not disturbed
        assert first_socket.receive_json()["type"] == "BOXES"
    assert wait_until(lambda: not live_camera._in_use)
    with client.websocket_connect(URL) as socket:
        assert start(socket, second, camera.camera_id)["type"] == "READY"


# ---------- sessions ----------

def test_frames_are_not_user_activity(client, db, camera, security, ai):
    last = now() - timedelta(minutes=20)
    db.execute(update(AuthSession).values(last_activity_at=last))
    db.commit()
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        for _ in range(3):
            socket.send_bytes(JPEG)
            socket.receive_json()
    db.expire_all()
    assert db.scalar(select(AuthSession.last_activity_at)) == last


def test_camera_stops_when_the_session_expires(client, db, camera, security, ai, monkeypatch):
    monkeypatch.setattr(settings, "ws_session_recheck_seconds", 0.2)
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        db.execute(update(AuthSession).values(last_activity_at=now() - timedelta(minutes=31)))
        db.commit()
        assert socket.receive_json() == {"type": "SESSION_EXPIRED"}
        expect_closed(socket)
    assert wait_until(lambda: not live_camera._in_use)


def test_camera_stops_after_sign_out(client, camera, security, ai, monkeypatch):
    monkeypatch.setattr(settings, "ws_session_recheck_seconds", 0.2)
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        client.post("/auth/safety/logout", headers=bearer(security[1]))
        assert socket.receive_json() == {"type": "SESSION_EXPIRED"}


# ---------- problems with the service ----------

def test_service_down_gives_a_clear_message_and_frees_the_camera(client, db, camera, security, ai):
    ai.available = False
    with client.websocket_connect(URL) as socket:
        answer = start(socket, security[1], camera.camera_id)
        assert answer["type"] == "ERROR" and "not available" in answer["detail"]
        expect_closed(socket, 1011)
    assert wait_until(lambda: not live_camera._in_use)
    assert _audits(db, "LIVE_CAMERA_STARTED") == []


@pytest.mark.parametrize("problem", ["stops", "hangs"])
def test_service_problem_while_streaming(client, camera, security, ai, monkeypatch, problem):
    monkeypatch.setattr(settings, "live_service_timeout_seconds", 0.3)
    with client.websocket_connect(URL) as socket:
        start(socket, security[1], camera.camera_id)
        ai.broken = problem == "stops"
        if problem == "hangs":
            ai.go.clear()
        socket.send_bytes(JPEG)
        assert "not available" in socket.receive_json()["detail"]
        expect_closed(socket, 1011)
    assert wait_until(lambda: not live_camera._in_use)


def test_the_real_link_sends_the_key_and_the_camera(client, camera, security, monkeypatch):
    """The real connection code against a small WebSocket server."""
    seen = {}

    def answer(connection):
        seen["path"], seen["key"] = connection.request.path, connection.request.headers["X-Service-Key"]
        for frame in connection:
            seen["frame"] = frame
            connection.send(json.dumps({"width": 1, "height": 1, "model_ms": 1, "boxes": []}))

    with serve(answer, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(settings, "safety_service_url", f"http://127.0.0.1:{server.socket.getsockname()[1]}")
        with client.websocket_connect(URL) as socket:
            assert start(socket, security[1], camera.camera_id)["type"] == "READY"
            socket.send_bytes(JPEG)
            assert socket.receive_json()["type"] == "BOXES"
        server.shutdown()
    assert seen == {"path": f"/live/{camera.camera_id}", "key": "test-service-key", "frame": JPEG}


# ---------- dev test page ----------

def test_dev_page_is_off_by_default(client, monkeypatch):
    assert type(settings).model_fields["dev_test_page"].default is False
    monkeypatch.setattr(settings, "dev_test_page", False)
    assert client.get("/dev/live-camera").status_code == 404


def test_dev_page_is_clearly_labelled_when_on(client, monkeypatch):
    monkeypatch.setattr(settings, "dev_test_page", True)
    page = client.get("/dev/live-camera")
    assert page.status_code == 200 and "DEV TEST PAGE, not the real frontend" in page.text
    assert "/dev/live-camera" not in client.get("/openapi.json").json()["paths"]
