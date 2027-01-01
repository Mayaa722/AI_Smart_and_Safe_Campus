"""Uploaded videos (step 2B), with a fake Safety AI service: upload checks, who may upload
and watch, status reports from the service, retry, detections from a video, and deleting
old videos."""
import base64
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app.config import settings
from app.core.models import AuditLog, Role
from app.core.service import now
from app.safety import uploads
from app.safety.models import Incident, VideoUpload
from tests.conftest import JPEG, SERVICE_HEADERS, bearer, wait_until

VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"fake video bytes" * 64


@pytest.fixture
def fake_service(monkeypatch):
    """Stands in for the Safety AI service: records the jobs it is given."""
    class Fake:
        jobs: list = []
        available = True

        def send_job(self, upload_id):
            if not self.available:
                raise ConnectionError("service down")
            self.jobs.append(upload_id)

    fake = Fake()
    fake.jobs = []
    monkeypatch.setattr(uploads, "send_job", fake.send_job)
    return fake


@pytest.fixture
def security(signed_in):
    return signed_in(Role.SECURITY)


def upload(client, token, name="clip.mp4", data=VIDEO, location="Library, ground floor"):
    form = {"location": location} if location is not None else {}
    return client.post("/safety/uploads", headers=bearer(token), data=form,
                       files={"file": (name, data, "video/mp4")})


def report(client, upload_id, **body):
    return client.post(f"/internal/uploads/{upload_id}/status", json=body, headers=SERVICE_HEADERS)


def _upload_row(db, upload_id) -> VideoUpload:
    db.expire_all()
    return db.get(VideoUpload, upload_id)


def _actions(db, upload_id) -> list[str]:
    db.expire_all()
    return list(db.scalars(select(AuditLog.action).where(AuditLog.entity_id == upload_id)
                           .order_by(AuditLog.timestamp)))


def _stored_files() -> list[Path]:
    return [p for p in Path(settings.upload_dir).iterdir() if p.is_file()]


@pytest.fixture(autouse=True)
def empty_upload_folder():
    for path in _stored_files():
        path.unlink()
    yield


# ---------- upload checks ----------

def test_security_uploads_a_video_and_processing_starts(client, db, security, fake_service):
    user, token = security
    response = upload(client, token)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "UPLOADED" and body["location"] == "Library, ground floor"
    assert body["size_bytes"] == len(VIDEO) and body["file_name"] == "clip.mp4"
    assert [str(j) for j in fake_service.jobs] == [body["upload_id"]]
    row = _upload_row(db, body["upload_id"])
    assert row.uploaded_by == user.user_id
    stored = Path(settings.upload_dir) / row.storage_uri
    assert stored.read_bytes() == VIDEO
    assert "VIDEO_UPLOADED" in _actions(db, row.upload_id)


@pytest.mark.parametrize("name", ["clip.MP4", "clip.avi", "clip.mov", "clip.mkv"])
def test_every_allowed_format_is_accepted(client, security, fake_service, name):
    assert upload(client, security[1], name=name).status_code == 201


@pytest.mark.parametrize("name", ["clip.webm", "notes.txt", "run.exe", "clip.mp4.exe", "noextension"])
def test_other_formats_are_refused_and_nothing_is_stored(client, db, security, fake_service, name):
    response = upload(client, security[1], name=name)
    assert response.status_code == 422
    assert "mp4" in response.json()["detail"]
    assert db.query(VideoUpload).count() == 0 and _stored_files() == [] and fake_service.jobs == []


def test_video_over_the_size_limit_is_refused_and_removed(client, db, security, fake_service, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_mb", 1)
    response = upload(client, security[1], data=b"\x00" * (1024 * 1024 + 10))
    assert response.status_code == 413
    assert "1 MB" in response.json()["detail"]
    assert db.query(VideoUpload).count() == 0 and _stored_files() == []


def test_declared_size_over_the_limit_is_refused_before_reading(client, security, fake_service, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_mb", 1)
    response = client.post("/safety/uploads", headers={**bearer(security[1]), "Content-Length": str(5 * 1024 * 1024)},
                           data={"location": "Gate"}, files={"file": ("clip.mp4", b"x", "video/mp4")})
    assert response.status_code in (400, 413)


def test_empty_file_is_refused(client, db, security, fake_service):
    assert upload(client, security[1], data=b"").status_code == 422
    assert db.query(VideoUpload).count() == 0


@pytest.mark.parametrize("location", [None, "", "x" * 201])
def test_location_is_required(client, db, security, fake_service, location):
    assert upload(client, security[1], location=location).status_code == 422
    assert db.query(VideoUpload).count() == 0


@pytest.mark.parametrize("role", [Role.CLINIC, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST])
def test_only_security_can_upload(client, signed_in, fake_service, role):
    _, token = signed_in(role)
    assert upload(client, token).status_code == 403
    assert client.get("/safety/uploads", headers=bearer(token)).status_code == 403


def test_upload_needs_a_login(client, fake_service):
    response = client.post("/safety/uploads", data={"location": "Gate"},
                           files={"file": ("clip.mp4", VIDEO, "video/mp4")})
    assert response.status_code == 401


# ---------- service not running, retry ----------

def test_service_down_marks_the_upload_failed_with_a_clear_reason(client, db, security, fake_service):
    fake_service.available = False
    body = upload(client, security[1]).json()
    assert body["status"] == "FAILED"
    assert "not available" in body["failure_reason"]
    assert _stored_files() != []  # the video is kept so Security can retry


def test_security_can_retry_after_a_failure(client, db, security, fake_service):
    fake_service.available = False
    upload_id = upload(client, security[1]).json()["upload_id"]
    fake_service.available = True
    response = client.post(f"/safety/uploads/{upload_id}/process", headers=bearer(security[1]))
    assert response.status_code == 200
    assert response.json()["status"] == "UPLOADED" and response.json()["failure_reason"] is None
    assert [str(j) for j in fake_service.jobs] == [upload_id]
    assert "VIDEO_PROCESSING_RETRIED" in _actions(db, _upload_row(db, upload_id).upload_id)


@pytest.mark.parametrize("state", ["UPLOADED", "PROCESSING", "DONE"])
def test_retry_only_after_a_failure(client, db, security, fake_service, state):
    upload_id = upload(client, security[1]).json()["upload_id"]
    db.execute(update(VideoUpload).where(VideoUpload.upload_id == upload_id).values(status=state))
    db.commit()
    assert client.post(f"/safety/uploads/{upload_id}/process", headers=bearer(security[1])).status_code == 409


def test_only_security_can_retry(client, signed_in, security, fake_service):
    fake_service.available = False
    upload_id = upload(client, security[1]).json()["upload_id"]
    _, clinic = signed_in(Role.CLINIC)
    assert client.post(f"/safety/uploads/{upload_id}/process", headers=bearer(clinic)).status_code == 403


# ---------- status reports from the service ----------

def test_status_reports_need_the_service_key(client, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    assert client.post(f"/internal/uploads/{upload_id}/status", json={"status": "PROCESSING"}).status_code == 401
    assert client.post(f"/internal/uploads/{upload_id}/status", json={"status": "PROCESSING"},
                       headers={"X-Service-Key": "wrong"}).status_code == 401
    assert client.post(f"/internal/uploads/{upload_id}/status", json={"status": "PROCESSING"},
                       headers=bearer(security[1])).status_code == 401


def test_processing_progress_then_done(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    assert report(client, upload_id, status="PROCESSING", progress_percent=10, duration_seconds=42.5).json()[
        "progress_percent"] == 10
    assert report(client, upload_id, status="PROCESSING", progress_percent=60).json()["progress_percent"] == 60
    # progress never goes back, and 100 is kept for DONE
    assert report(client, upload_id, status="PROCESSING", progress_percent=30).json()["progress_percent"] == 60
    assert report(client, upload_id, status="PROCESSING", progress_percent=100).json()["progress_percent"] == 99
    done = report(client, upload_id, status="DONE").json()
    assert done["status"] == "DONE" and done["progress_percent"] == 100
    assert done["duration_seconds"] == 42.5 and done["processed_at"] is not None
    actions = _actions(db, _upload_row(db, upload_id).upload_id)
    assert actions.count("VIDEO_PROCESSING_STARTED") == 1 and "VIDEO_PROCESSED" in actions


def test_failed_needs_a_reason_and_is_shown_to_security(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    assert report(client, upload_id, status="FAILED").status_code == 422
    response = report(client, upload_id, status="FAILED", failure_reason="Video is longer than 10 minutes")
    assert response.status_code == 200
    shown = client.get(f"/safety/uploads/{upload_id}", headers=bearer(security[1])).json()
    assert shown["status"] == "FAILED" and shown["failure_reason"] == "Video is longer than 10 minutes"
    assert "VIDEO_PROCESSING_FAILED" in _actions(db, _upload_row(db, upload_id).upload_id)


@pytest.mark.parametrize("start, new", [("DONE", "PROCESSING"), ("DONE", "FAILED"), ("FAILED", "PROCESSING"),
                                        ("FAILED", "DONE"), ("UPLOADED", "DONE")])
def test_service_cannot_make_other_status_moves(client, db, security, fake_service, start, new):
    upload_id = upload(client, security[1]).json()["upload_id"]
    db.execute(update(VideoUpload).where(VideoUpload.upload_id == upload_id).values(status=start))
    db.commit()
    body = {"status": new, "failure_reason": "x"} if new == "FAILED" else {"status": new}
    assert report(client, upload_id, **body).status_code == 409


def test_service_cannot_set_uploaded(client, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    assert report(client, upload_id, status="UPLOADED").status_code == 422


def test_unknown_upload_is_404(client):
    import uuid
    assert report(client, uuid.uuid4(), status="PROCESSING").status_code == 404


def test_security_sees_progress_live(client, security, fake_service):
    from tests.test_safety_live import connect
    upload_id = upload(client, security[1]).json()["upload_id"]
    ws, socket = connect(client, "/ws/safety", security[1])
    try:
        report(client, upload_id, status="PROCESSING", progress_percent=25)
        message = socket.receive_json()
        assert message["type"] == "UPLOAD_PROGRESS"
        assert message["data"]["upload_id"] == upload_id and message["data"]["progress_percent"] == 25
    finally:
        ws.__exit__(None, None, None)


# ---------- watching and downloading the video ----------

def test_security_can_watch_the_video_and_seek(client, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    whole = client.get(f"/safety/uploads/{upload_id}/video", headers=bearer(security[1]))
    assert whole.status_code == 200 and whole.content == VIDEO
    assert whole.headers["cache-control"] == "no-store"
    part = client.get(f"/safety/uploads/{upload_id}/video", headers={**bearer(security[1]), "Range": "bytes=4-11"})
    assert part.status_code == 206 and part.content == VIDEO[4:12]


@pytest.mark.parametrize("role", [Role.CLINIC, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST])
def test_only_security_can_watch_the_video(client, signed_in, security, fake_service, role):
    upload_id = upload(client, security[1]).json()["upload_id"]
    _, token = signed_in(role)
    assert client.get(f"/safety/uploads/{upload_id}/video", headers=bearer(token)).status_code == 403
    assert client.get(f"/safety/uploads/{upload_id}", headers=bearer(token)).status_code == 403


def test_video_has_no_public_link(client, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    assert client.get(f"/safety/uploads/{upload_id}/video").status_code == 401


def test_service_downloads_the_video_with_its_key_only(client, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    assert client.get(f"/internal/uploads/{upload_id}/video", headers=SERVICE_HEADERS).content == VIDEO
    assert client.get(f"/internal/uploads/{upload_id}/video").status_code == 401
    assert client.get(f"/internal/uploads/{upload_id}/video", headers=bearer(security[1])).status_code == 401


# ---------- detections from an uploaded video ----------

def detect_upload(client, upload_id, event_type, confidence, offset, image=JPEG):
    body = {"source_type": "UPLOAD", "upload_id": upload_id, "event_type": event_type,
            "confidence": confidence, "video_offset_seconds": offset,
            "image_base64": base64.b64encode(image).decode()}
    response = client.post("/internal/detections", json=body, headers=SERVICE_HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def _incident(db, incident_id) -> Incident:
    db.expire_all()
    return db.get(Incident, incident_id)


def test_a_dismissed_danger_is_not_reported_again_in_the_same_video(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    fire = detect_upload(client, upload_id, "FIRE", 0.6, 4)
    client.post(f"/safety/incidents/{fire['incident_id']}/dismiss", headers=bearer(security[1]),
                json={"reason": "Cooking video"})
    db.execute(update(Incident).values(closed_at=now() - timedelta(days=1)))
    db.commit()
    assert detect_upload(client, upload_id, "FIRE", 0.9, 90)["result"] == "ignored_cooldown"
    assert detect_upload(client, upload_id, "SMOKE", 0.9, 91)["result"] == "ignored_cooldown"
    again = upload(client, security[1], name="again.mp4").json()["upload_id"]
    assert detect_upload(client, again, "FIRE", 0.9, 4)["result"] == "created"


def test_detection_from_a_video_opens_an_incident_with_its_time(client, db, security, fake_service):
    upload_id = upload(client, security[1], location="Cafeteria").json()["upload_id"]
    result = detect_upload(client, upload_id, "FIRE", 0.6, 12.4)
    assert result["result"] == "created"
    incident = _incident(db, result["incident_id"])
    assert incident.source_type == "UPLOAD" and incident.location == "Cafeteria"
    assert incident.video_offset_seconds == 12.4 and incident.evidence_uri is not None
    listed = client.get(f"/safety/uploads/{upload_id}", headers=bearer(security[1])).json()["incidents"]
    assert [i["incident_id"] for i in listed] == [result["incident_id"]]
    assert listed[0]["video_offset_seconds"] == 12.4


def test_better_frame_moves_the_time_and_evidence(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    first = detect_upload(client, upload_id, "FIRE", 0.5, 3.0)["incident_id"]
    old_evidence = _incident(db, first).evidence_uri
    detect_upload(client, upload_id, "FIRE", 0.4, 4.0)  # weaker: time stays
    assert _incident(db, first).video_offset_seconds == 3.0
    detect_upload(client, upload_id, "FIRE", 0.9, 9.0)  # stronger: best frame moves
    incident = _incident(db, first)
    assert incident.video_offset_seconds == 9.0 and incident.confidence_score == 0.9
    assert incident.evidence_uri != old_evidence and incident.detection_count == 3


def test_time_and_evidence_frozen_after_confirm(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    incident_id = detect_upload(client, upload_id, "FIRE", 0.5, 3.0)["incident_id"]
    client.post(f"/safety/incidents/{incident_id}/confirm", headers=bearer(security[1]),
                json={"action_type": "EVACUATE", "instructions": "Leave now."})
    before = _incident(db, incident_id).evidence_uri
    detect_upload(client, upload_id, "FIRE", 0.95, 20.0)
    incident = _incident(db, incident_id)
    assert incident.video_offset_seconds == 3.0 and incident.evidence_uri == before
    assert incident.confidence_score == 0.5 and incident.detection_count == 2


def test_video_time_is_refused_for_cameras(client, camera):
    body = {"source_type": "CAMERA", "camera_id": str(camera.camera_id), "event_type": "FIRE",
            "confidence": 0.9, "video_offset_seconds": 2.0}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).status_code == 422


def test_negative_video_time_is_refused(client, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    body = {"source_type": "UPLOAD", "upload_id": upload_id, "event_type": "FIRE",
            "confidence": 0.9, "video_offset_seconds": -1}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).status_code == 422


def test_fire_and_smoke_in_one_video_are_one_incident(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    smoke = detect_upload(client, upload_id, "SMOKE", 0.7, 1.0)["incident_id"]
    fire = detect_upload(client, upload_id, "FIRE", 0.6, 5.0)
    assert fire["incident_id"] == smoke and fire["result"] == "upgraded_to_fire"
    incident = _incident(db, smoke)
    assert incident.event_type == "FIRE" and incident.video_offset_seconds == 5.0


def test_two_videos_are_separate_incidents(client, db, security, fake_service):
    first = upload(client, security[1]).json()["upload_id"]
    second = upload(client, security[1]).json()["upload_id"]
    a = detect_upload(client, first, "FIRE", 0.6, 1.0)["incident_id"]
    b = detect_upload(client, second, "FIRE", 0.6, 1.0)["incident_id"]
    assert a != b


# ---------- deleting old videos ----------

def _age(db, upload_id, days, status="DONE"):
    db.execute(update(VideoUpload).where(VideoUpload.upload_id == upload_id)
               .values(status=status, processed_at=now() - timedelta(days=days)))
    db.commit()


def _end_incidents(db, upload_id, status, days_ago):
    db.execute(update(Incident).where(Incident.upload_id == upload_id)
               .values(status=status, closed_at=now() - timedelta(days=days_ago),
                       last_seen_at=now() - timedelta(days=days_ago)))
    db.commit()


def test_video_without_incident_is_deleted_after_the_retention_period(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    _age(db, upload_id, settings.upload_retention_days + 1)
    assert [str(u) for u in uploads.delete_old_videos(db)] == [upload_id]
    assert _stored_files() == []
    row = _upload_row(db, upload_id)
    assert row.video_deleted_at is not None  # the row stays, only the file goes
    assert client.get(f"/safety/uploads/{upload_id}/video", headers=bearer(security[1])).status_code == 404
    assert client.get(f"/safety/uploads/{upload_id}", headers=bearer(security[1])).json()["video_available"] is False
    assert "VIDEO_DELETED" in _actions(db, row.upload_id)


def test_recent_video_is_kept(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    _age(db, upload_id, settings.upload_retention_days - 1)
    assert uploads.delete_old_videos(db) == [] and len(_stored_files()) == 1


def test_video_kept_while_its_incident_is_open(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    detect_upload(client, upload_id, "FIRE", 0.6, 1.0)
    _age(db, upload_id, 90)
    assert uploads.delete_old_videos(db) == [] and len(_stored_files()) == 1


def test_retention_counts_from_when_the_incident_ended(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    detect_upload(client, upload_id, "FIRE", 0.6, 1.0)
    _age(db, upload_id, 90)
    _end_incidents(db, upload_id, "CLOSED", days_ago=settings.upload_retention_days - 1)
    assert uploads.delete_old_videos(db) == []
    _end_incidents(db, upload_id, "CLOSED", days_ago=settings.upload_retention_days + 1)
    assert [str(u) for u in uploads.delete_old_videos(db)] == [upload_id]
    assert _incident(db, db.scalar(select(Incident.incident_id).where(
        Incident.upload_id == upload_id))) is not None  # the incident record stays


def test_video_still_processing_is_never_deleted(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    _age(db, upload_id, 90, status="PROCESSING")
    assert uploads.delete_old_videos(db) == []


def test_deleted_video_cannot_be_processed_again(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]
    _age(db, upload_id, settings.upload_retention_days + 1, status="FAILED")
    uploads.delete_old_videos(db)
    assert client.post(f"/safety/uploads/{upload_id}/process", headers=bearer(security[1])).status_code == 409


# ---------- the boxes on the playing video ----------

BOX = {"label": "FIRE", "confidence": 0.8, "x1": 0.1, "y1": 0.2, "x2": 0.5, "y2": 0.6}


def _boxes(client, upload_id, frames, **more):
    return client.post(f"/internal/uploads/{upload_id}/boxes", headers=SERVICE_HEADERS,
                       json={"frames": frames, **more})


def test_security_gets_the_boxes_while_the_video_is_checked(client, security, fake_service, signed_in):
    upload_id = upload(client, security[1]).json()["upload_id"]
    url = f"/safety/uploads/{upload_id}/boxes"
    assert client.get(url, headers=bearer(security[1])).json()["available"] is False
    assert _boxes(client, upload_id, []).status_code == 409  # not started yet
    report(client, upload_id, status="PROCESSING")
    window = {"start": 0, "end": 2, "score": 0.6, "people": 3, "alarm": "POSSIBLE_VIOLENCE"}
    assert _boxes(client, upload_id, [{"t": 0, "boxes": []}], windows=[window]).status_code == 204
    assert _boxes(client, upload_id, [{"t": 0.2, "boxes": [BOX]}], fire_from=0.2,
                  limits={"fire": 0.21}).status_code == 204
    seen = client.get(url, headers=bearer(security[1])).json()
    assert [f["t"] for f in seen["frames"]] == [0, 0.2] and seen["frames"][1]["boxes"][0]["x2"] == 0.5
    assert seen["windows"][0]["alarm"] == "POSSIBLE_VIOLENCE" and seen["fire_from"] == 0.2
    assert seen["crowd_threshold"] == settings.crowd_threshold and seen["limits"] == {"fire": 0.21}
    assert client.get(url, headers=bearer(signed_in(Role.CLINIC)[1])).status_code == 403
    assert client.get(url).status_code == 401
    assert client.post(f"/internal/uploads/{upload_id}/boxes", json={"frames": []}).status_code == 401
    assert _boxes(client, upload_id, [{"t": 0, "boxes": [{**BOX, "x2": 7}]}]).status_code == 422


def test_security_watches_the_playable_copy_and_the_service_the_original(client, security, fake_service):
    upload_id = upload(client, security[1], name="clip.avi").json()["upload_id"]
    report(client, upload_id, status="PROCESSING")
    put = client.put(f"/internal/uploads/{upload_id}/playable", content=b"webm bytes", headers=SERVICE_HEADERS)
    assert put.status_code == 204
    watched = client.get(f"/safety/uploads/{upload_id}/video", headers=bearer(security[1]))
    assert watched.content == b"webm bytes" and watched.headers["content-type"] == "video/webm"
    assert client.get(f"/internal/uploads/{upload_id}/video", headers=SERVICE_HEADERS).content == VIDEO


def test_the_website_knows_when_the_copy_is_ready(client, security, fake_service):
    upload_id = upload(client, security[1], name="clip.avi").json()["upload_id"]

    def state():
        seen = client.get(f"/safety/uploads/{upload_id}/boxes", headers=bearer(security[1])).json()
        return seen["copy_ready"], seen["checking"]

    assert state() == (False, True)
    report(client, upload_id, status="PROCESSING")
    assert state() == (False, True)
    client.put(f"/internal/uploads/{upload_id}/playable", content=b"webm bytes", headers=SERVICE_HEADERS)
    assert state() == (True, True)
    report(client, upload_id, status="DONE")
    assert state() == (True, False)


def test_boxes_and_copy_go_when_the_video_is_tried_again_or_deleted(client, db, security, fake_service):
    upload_id = upload(client, security[1]).json()["upload_id"]

    def check_and_end(end):
        report(client, upload_id, status="PROCESSING")
        _boxes(client, upload_id, [{"t": 0, "boxes": [BOX]}])
        client.put(f"/internal/uploads/{upload_id}/playable", content=b"x", headers=SERVICE_HEADERS)
        assert len(_stored_files()) == 3
        report(client, upload_id, **end)

    check_and_end({"status": "FAILED", "failure_reason": "x"})
    client.post(f"/safety/uploads/{upload_id}/process", headers=bearer(security[1]))
    assert len(_stored_files()) == 1
    check_and_end({"status": "DONE"})
    db.execute(update(VideoUpload).where(VideoUpload.upload_id == upload_id).values(
        processed_at=now() - timedelta(days=settings.upload_retention_days + 1)))
    db.commit()
    uploads.delete_old_videos(db)
    assert _stored_files() == []


def test_the_player_streams_with_a_ticket_for_this_video_only(client, security, fake_service, signed_in):
    first, other = (upload(client, security[1]).json()["upload_id"] for _ in range(2))
    url = f"/safety/uploads/{first}/stream"
    assert client.get(f"/safety/uploads/{first}/ticket", headers=bearer(signed_in(Role.CLINIC)[1])).status_code == 403
    ticket = client.get(f"/safety/uploads/{first}/ticket", headers=bearer(security[1])).json()["ticket"]
    assert security[1] not in ticket
    part = client.get(url, params={"ticket": ticket}, headers={"Range": "bytes=4-7"})
    assert part.status_code == 206 and part.content == b"ftyp"
    assert client.get(f"/safety/uploads/{other}/stream", params={"ticket": ticket}).status_code == 401
    session, ends, code = ticket.split(".")
    for wrong in ("", "x", "a.b.c", f"{session}.{int(ends) + 9}.{code}", f"{session}.{ends}.é"):
        assert client.get(url, params={"ticket": wrong}).status_code == 401
    assert client.get("/safety/uploads", headers=bearer(ticket)).status_code == 401  # it is not a sign-in
    client.post("/auth/safety/logout", headers=bearer(security[1]))
    assert client.get(url, params={"ticket": ticket}).status_code == 401


def test_a_watch_ticket_ends(client, security, fake_service, monkeypatch):
    from app.core import service
    monkeypatch.setattr(service, "TICKET_SECONDS", -1)
    upload_id = upload(client, security[1]).json()["upload_id"]
    ticket = client.get(f"/safety/uploads/{upload_id}/ticket", headers=bearer(security[1])).json()["ticket"]
    assert client.get(f"/safety/uploads/{upload_id}/stream", params={"ticket": ticket}).status_code == 401
