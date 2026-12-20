"""Live camera frames with a fake model and a fake backend: boxes, one detection per class per
second, the service key, and frames that cannot be read."""
import base64
import threading
import uuid

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import main
from config import settings
from live import LiveCamera

KEY = {"X-Service-Key": "test-service-key"}
CAMERA = str(uuid.uuid4())


def frame(width=640, height=480) -> bytes:
    return cv2.imencode(".jpg", np.full((height, width, 3), 90, np.uint8))[1].tobytes()


def fire(p):
    return (1, p, 10, 20, 60, 80)


def smoke(p):
    return (0, p, 5, 5, 50, 50)


class Scene:
    """What the fake model sees, a clock the test moves, and the detections sent."""

    def __init__(self):
        self.boxes, self.time, self.sent = [], 0.0, []
        self.camera = LiveCamera(CAMERA, lambda f: self.boxes, self.sent.append, clock=lambda: self.time)

    def at(self, seconds, *boxes):
        self.time, self.boxes = seconds, list(boxes)
        return self.camera.check(frame())

    def detections(self):
        self.camera.close()
        return [(d["event_type"], d["confidence"]) for d in self.sent]


def test_boxes_come_back_with_the_frame_size():
    answer = Scene().at(0, fire(0.8124), smoke(0.5))
    assert (answer["width"], answer["height"]) == (640, 480)
    assert answer["boxes"] == [
        {"label": "fire", "confidence": 0.812, "x1": 10, "y1": 20, "x2": 60, "y2": 80},
        {"label": "smoke", "confidence": 0.5, "x1": 5, "y1": 5, "x2": 50, "y2": 50}]


def test_first_detection_is_sent_at_once_with_evidence():
    scene = Scene()
    scene.at(0, fire(0.8))
    scene.camera.sender.submit(lambda: None).result()  # wait for the sender, without closing the camera
    [sent] = scene.sent
    assert sent["source_type"] == "CAMERA" and sent["camera_id"] == CAMERA and "video_offset_seconds" not in sent
    assert base64.b64decode(sent["image_base64"]).startswith(b"\xff\xd8\xff")


def test_one_detection_per_second_with_the_best_frame():
    scene = Scene()
    for seconds, confidence in [(0, 0.5), (0.2, 0.6), (0.4, 0.9), (0.8, 0.7), (1.0, 0.4), (1.2, 0.3), (1.4, 0.35)]:
        scene.at(seconds, fire(confidence))
    # 0.5 at once; 0.9 is the best until second 1; 0.35 is the best left when the camera closes
    assert scene.detections() == [("FIRE", 0.5), ("FIRE", 0.9), ("FIRE", 0.35)]


def test_smoke_and_fire_are_counted_separately():
    scene = Scene()
    scene.at(0, fire(0.6), smoke(0.5))
    assert scene.detections() == [("SMOKE", 0.5), ("FIRE", 0.6)]


def test_nothing_seen_sends_nothing():
    scene = Scene()
    assert scene.at(0)["boxes"] == [] and scene.detections() == []


def test_a_backend_problem_does_not_stop_the_boxes():
    def broken(_):
        raise ConnectionError("backend down")
    camera = LiveCamera(CAMERA, lambda f: [fire(0.8)], broken)
    assert len(camera.check(frame())["boxes"]) == 1 and len(camera.check(frame())["boxes"]) == 1
    camera.close()


@pytest.mark.parametrize("data", [b"", b"\xff\xd8\xffnot really a jpeg"])
def test_unreadable_frame_gives_an_error(data):
    assert Scene().camera.check(data) == {"error": "This frame could not be read"}


# ---------- the /live socket ----------

class FakeBackend:
    def __init__(self):
        self.detections = []

    def detection(self, body):
        self.detections.append(body)


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(settings, "safety_service_key", KEY["X-Service-Key"])
    backend = FakeBackend()
    main.app.state.find, main.app.state.backend = lambda f: [fire(0.7)], backend
    with TestClient(main.app) as client:
        yield client, backend
    main.app.state.find = main.app.state.backend = None


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": "wrong"}])
def test_live_needs_the_service_key(service, headers):
    with pytest.raises(WebSocketDisconnect):
        with service[0].websocket_connect(f"/live/{CAMERA}", headers=headers):
            pass


def test_live_socket_answers_every_frame(service):
    client, backend = service
    with client.websocket_connect(f"/live/{CAMERA}", headers=KEY) as socket:
        for data, key in [(frame(), "boxes"), (b"broken", "error"), (frame(), "boxes")]:
            socket.send_bytes(data)
            assert key in socket.receive_json()
    assert [d["event_type"] for d in backend.detections][0] == "FIRE"


def test_video_jobs_and_live_frames_never_use_the_model_together(monkeypatch):
    monkeypatch.setattr(settings, "safety_service_key", KEY["X-Service-Key"])
    running, most, guard = 0, 0, threading.Lock()

    def find(_):
        nonlocal running, most
        with guard:
            running += 1
            most = max(most, running)
        threading.Event().wait(0.02)
        with guard:
            running -= 1
        return []

    main.app.state.find, main.app.state.backend = find, FakeBackend()
    with TestClient(main.app):
        assert main.app.state.worker.find is main.app.state.live_find
        threads = [threading.Thread(target=main.app.state.live_find, args=(None,)) for _ in range(5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
    main.app.state.find = main.app.state.backend = None
    assert most == 1
