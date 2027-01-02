"""Recorded moments of live dangers: what is saved, who may watch it, and when it is deleted."""
import json
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.core.models import AuditLog, Role
from app.core.service import now
from app.safety import clips, live
from app.safety.models import Incident, IncidentClip
from tests.conftest import JPEG, bearer, wait_until
from tests.test_safety_live_camera import URL, ai, start  # noqa: F401 (ai is a fixture)


class Clock:
    time = 1000.0

    def __call__(self):
        return self.time


class Film:
    """A running camera that makes one numbered picture per second."""

    def __init__(self, camera_id, clock):
        self.clock, self.number, self.camera_id = clock, 0, camera_id
        self.memory = clips.open_camera(camera_id)

    def run(self, seconds):
        for _ in range(seconds):
            self.clock.time += 1
            self.number += 1
            self.memory.add(JPEG + str(self.number).encode())


@pytest.fixture
def film(camera, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(clips, "clock", clock)
    running = Film(camera.camera_id, clock)
    yield running
    running.memory.stop()
    clips._writer.submit(lambda: None).result()  # nothing may be written during the next test
    clips.forget(camera.camera_id, running.memory)


@pytest.fixture(autouse=True)
def no_old_files():
    for path in _files():
        path.unlink()


@pytest.fixture
def security(signed_in):
    return signed_in(Role.SECURITY)[1]


def _files():
    return list((Path(settings.upload_dir) / "clips").glob("*"))


def _written():
    clips._writer.submit(lambda: None).result(timeout=5)


def _clips(client, token, incident_id):
    return client.get(f"/safety/incidents/{incident_id}", headers=bearer(token)).json()["clips"]


def _pictures(client, token, clip_id):
    """Reads the file like the website does: the seconds and the number of each picture."""
    response = client.get(f"/safety/clips/{clip_id}", headers=bearer(token))
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.content
    assert data.startswith(clips.MAGIC)
    at = len(clips.MAGIC) + 4
    length = int.from_bytes(data[at - 4:at], "big")
    header, at, numbers = json.loads(data[at:at + length]), at + length, []
    for size in header["sizes"]:
        assert data[at:at + size].startswith(JPEG)
        numbers.append(int(data[at + len(JPEG):at + size]))
        at += size
    assert at == len(data)
    return header["times"], numbers


# ---------- what is saved ----------

def test_the_seconds_before_are_ready_at_once_and_the_seconds_after_follow(client, film, detect, security, monkeypatch):
    sent = []
    monkeypatch.setattr(live, "publish", lambda message: (sent.append(message), message.close()))
    film.run(30)
    incident_id = detect("FIRE", 0.9)["incident_id"]
    [clip] = _clips(client, security, incident_id)
    assert (clip["event_type"], clip["seconds"], clip["moment_seconds"], clip["complete"]) == ("FIRE", 10, 10, False)
    assert _pictures(client, security, clip["clip_id"])[1] == list(range(20, 31))

    sent.clear()
    film.run(15)
    _written()
    [full] = _clips(client, security, incident_id)
    assert (full["clip_id"], full["seconds"], full["moment_seconds"], full["complete"]) == (clip["clip_id"], 20, 10, True)
    times, numbers = _pictures(client, security, clip["clip_id"])
    assert numbers == list(range(20, 41)) and times == list(range(21))
    assert len(sent) == 1 and len(_files()) == 1  # Security is told once, and no unfinished file is left


def test_smoke_that_becomes_fire_has_two_recordings(client, film, detect, security):
    film.run(12)
    incident_id = detect("SMOKE", 0.9)["incident_id"]
    film.run(5)
    assert detect("FIRE", 0.9)["incident_id"] == incident_id
    film.run(20)
    _written()
    smoke, fire = _clips(client, security, incident_id)
    assert (smoke["event_type"], fire["event_type"]) == ("SMOKE", "FIRE")
    assert smoke["complete"] and fire["complete"]
    assert _pictures(client, security, smoke["clip_id"])[1] == list(range(2, 23))
    assert _pictures(client, security, fire["clip_id"])[1] == list(range(7, 28))


def test_the_same_danger_again_makes_no_second_recording(client, film, detect, security):
    film.run(12)
    incident_id = detect("FIRE", 0.9)["incident_id"]
    film.run(3)
    detect("FIRE", 0.95)
    assert len(_clips(client, security, incident_id)) == 1


def test_a_camera_that_stops_early_leaves_a_shorter_recording(client, film, detect, security):
    film.run(4)
    incident_id = detect("VIOLENCE", 0.9)["incident_id"]
    film.run(3)
    film.memory.stop()
    _written()
    [clip] = _clips(client, security, incident_id)
    assert (clip["seconds"], clip["moment_seconds"], clip["complete"]) == (6, 3, True)


def test_a_detection_just_after_the_camera_stopped_is_still_recorded(client, film, detect, security):
    film.run(12)
    film.memory.stop()
    [clip] = _clips(client, security, detect("FIRE", 0.9)["incident_id"])
    assert clip["seconds"] == 10 and clip["complete"]


def test_nothing_is_saved_without_a_danger_to_review(client, db, film, detect):
    film.run(60)
    assert len(film.memory.frames) == 11  # only the newest 10 seconds, in memory
    assert detect("SMOKE", 0.35)["result"] == "logged"
    assert _files() == [] and db.scalars(select(IncidentClip)).all() == []


def test_an_incident_without_a_running_camera_has_no_recording(client, detect, security):
    assert _clips(client, security, detect("FIRE", 0.9)["incident_id"]) == []


def test_a_recording_problem_never_stops_the_incident(client, film, detect, security, monkeypatch):
    def full_disk(*_):
        raise OSError("No space left on device")
    monkeypatch.setattr(clips, "_write", full_disk)
    film.run(5)
    incident_id = detect("FIRE", 0.9)["incident_id"]
    incident = client.get(f"/safety/incidents/{incident_id}", headers=bearer(security)).json()
    assert (incident["status"], incident["clips"]) == ("PENDING_REVIEW", [])


def test_recordings_can_be_turned_off(client, film, detect, security, monkeypatch):
    monkeypatch.setattr(settings, "clip_seconds_before", 0)
    monkeypatch.setattr(settings, "clip_seconds_after", 0)
    film.run(5)
    assert _clips(client, security, detect("FIRE", 0.9)["incident_id"]) == [] and _files() == []


def test_too_many_pictures_do_not_fill_the_memory(film):
    for _ in range(1000):
        film.clock.time += 0.001
        film.memory.add(JPEG)
    assert len(film.memory.frames) <= 2 * settings.live_max_fps + 1


def test_the_live_camera_connection_is_recorded(client, db, camera, security, ai, detect):  # noqa: F811
    with client.websocket_connect(URL) as socket:
        start(socket, security, camera.camera_id)
        for _ in range(3):
            socket.send_bytes(JPEG)
            socket.receive_json()
        incident_id = detect("FIRE", 0.9)["incident_id"]
        assert len(_clips(client, security, incident_id)) == 1
    assert wait_until(lambda: _clips(client, security, incident_id)[0]["complete"])
    _written()


def test_the_recording_has_the_boxes_of_the_live_camera(client, film, detect, security):
    film.run(3)
    _, frame, _ = film.memory.frames[1]
    film.memory.saw(frame, {"width": 200, "height": 100, "boxes": [
        {"label": "fire", "confidence": 0.8, "x1": 20, "y1": 10, "x2": 100, "y2": 90}], "people": [
        {"x1": 100, "y1": 20, "x2": 200, "y2": 100, "group": True}]})
    [clip] = _clips(client, security, detect("FIRE", 0.9)["incident_id"])
    data = client.get(f"/safety/clips/{clip['clip_id']}", headers=bearer(security)).content
    header = json.JSONDecoder().raw_decode(data[len(clips.MAGIC) + 4:].split(b"\xff", 1)[0].decode())[0]
    box = {"label": "FIRE", "confidence": 0.8, "x1": 0.1, "y1": 0.1, "x2": 0.5, "y2": 0.9}
    person = {"label": "PERSON", "confidence": None, "x1": 0.5, "y1": 0.2, "x2": 1.0, "y2": 1.0, "group": True}
    assert header["boxes"] == [None, [box, person], None]


# ---------- who may watch ----------

def test_only_signed_in_security_can_watch(client, film, detect, security, signed_in):
    film.run(5)
    [clip] = _clips(client, security, detect("FIRE", 0.9)["incident_id"])
    url = f"/safety/clips/{clip['clip_id']}"
    assert client.get(url).status_code == 401
    for role in (Role.CLINIC, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST):
        assert client.get(url, headers=bearer(signed_in(role)[1])).status_code == 403
    assert client.get(f"/safety/clips/{uuid.uuid4()}", headers=bearer(security)).status_code == 404


# ---------- when it is deleted ----------

def _end(db, incident_id, status, days_ago):
    db.execute(update(Incident).where(Incident.incident_id == uuid.UUID(incident_id)).values(
        status=status, closed_at=now() - timedelta(days=days_ago) if status == "CLOSED" else None,
        last_seen_at=now() - timedelta(days=days_ago)))
    db.commit()


def test_recordings_are_deleted_some_time_after_the_incident_ended(client, db, film, detect, security):
    film.run(5)
    incident_id = detect("FIRE", 0.9)["incident_id"]
    film.memory.stop()
    _written()
    [clip] = _clips(client, security, incident_id)

    _end(db, incident_id, "PENDING_REVIEW", 90)  # an open incident keeps its recording
    assert clips.delete_old_clips(db) == []
    _end(db, incident_id, "CLOSED", settings.clip_retention_days - 1)
    assert clips.delete_old_clips(db) == [] and len(_files()) == 1

    _end(db, incident_id, "CLOSED", settings.clip_retention_days + 1)
    assert [str(c) for c in clips.delete_old_clips(db)] == [clip["clip_id"]]
    assert _files() == [] and _clips(client, security, incident_id) == []
    assert client.get(f"/safety/clips/{clip['clip_id']}", headers=bearer(security)).status_code == 404
    assert db.scalar(select(AuditLog).where(AuditLog.action == "CLIP_DELETED")) is not None
    assert clips.delete_old_clips(db) == []
