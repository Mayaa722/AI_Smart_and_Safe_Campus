"""Detections from the Safety AI service: thresholds, grouping, cooldown, LOGGED rows,
FIRE/SMOKE merging and frozen evidence. Uses fake detections."""
import base64
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.core.models import Role
from app.core.service import now
from app.safety import evidence
from app.safety.models import Incident, VideoUpload
from tests.conftest import JPEG, SERVICE_HEADERS, bearer


def _incident(db, incident_id) -> Incident:
    db.expire_all()
    return db.get(Incident, incident_id)


def _count(db) -> int:
    db.expire_all()
    return db.query(Incident).count()


def _confirm(client, token, incident_id):
    response = client.post(f"/safety/incidents/{incident_id}/confirm", headers=bearer(token),
                           json={"action_type": "AVOID_AREA", "instructions": "Stay away."})
    assert response.status_code == 200, response.text


# ---------- service key and input ----------

def test_detections_need_the_service_key(client, camera):
    body = {"source_type": "CAMERA", "camera_id": str(camera.camera_id), "event_type": "FIRE", "confidence": 0.9}
    assert client.post("/internal/detections", json=body).status_code == 401
    assert client.post("/internal/detections", json=body, headers={"X-Service-Key": "wrong"}).status_code == 401


def test_unknown_camera_is_refused(client):
    body = {"source_type": "CAMERA", "camera_id": "00000000-0000-0000-0000-000000000000",
            "event_type": "FIRE", "confidence": 0.9}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).status_code == 404


def test_source_type_must_match_the_id_given(client, camera):
    body = {"source_type": "UPLOAD", "camera_id": str(camera.camera_id), "event_type": "FIRE", "confidence": 0.9}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).status_code == 422


# ---------- thresholds and severity ----------

def test_detection_below_the_model_threshold_is_ignored(detect, db):
    assert detect("FIRE", 0.10)["result"] == "ignored_below_threshold"
    assert _count(db) == 0


@pytest.mark.parametrize("event_type, confidence, severity", [
    ("FIRE", 0.30, "HIGH"), ("SMOKE", 0.60, "MEDIUM"), ("VIOLENCE", 0.80, "HIGH")])
def test_new_incident_goes_to_review_with_default_severity(detect, db, event_type, confidence, severity):
    result = detect(event_type, confidence)
    incident = _incident(db, result["incident_id"])
    assert result["result"] == "created"
    assert (incident.status, incident.severity, incident.priority) == ("PENDING_REVIEW", severity, "NORMAL")


def test_weak_fire_still_goes_to_review(detect, db):
    """Only smoke can be LOW: fire always goes to review."""
    incident = _incident(db, detect("FIRE", 0.25)["incident_id"])
    assert incident.status == "PENDING_REVIEW"


# ---------- LOGGED rows ----------

def test_weak_smoke_is_only_logged(detect, db):
    result = detect("SMOKE", 0.35)
    incident = _incident(db, result["incident_id"])
    assert result["result"] == "logged"
    assert (incident.status, incident.severity) == ("LOGGED", "LOW")


def test_repeated_weak_smoke_updates_the_same_logged_row(detect, db):
    first = detect("SMOKE", 0.31)
    second = detect("SMOKE", 0.36)
    assert second == {"result": "logged_updated", "incident_id": first["incident_id"]}
    incident = _incident(db, first["incident_id"])
    assert (incident.detection_count, incident.confidence_score) == (2, 0.36)
    assert _count(db) == 1


def test_a_logged_row_never_blocks_a_stronger_detection(detect, db):
    logged = detect("SMOKE", 0.35)
    strong = detect("SMOKE", 0.70)
    assert strong["result"] == "created"
    assert strong["incident_id"] != logged["incident_id"]
    assert _incident(db, strong["incident_id"]).status == "PENDING_REVIEW"


def test_weak_smoke_updates_an_open_smoke_incident_instead_of_logging(detect, db):
    open_incident = detect("SMOKE", 0.70)
    result = detect("SMOKE", 0.33)
    assert result == {"result": "updated", "incident_id": open_incident["incident_id"]}
    assert _count(db) == 1


# ---------- grouping ----------

def test_repeated_detections_update_one_incident_with_the_highest_confidence(detect, db):
    first = detect("FIRE", 0.50, image=JPEG + b"-first")
    detect("FIRE", 0.80, image=JPEG + b"-best")
    detect("FIRE", 0.60, image=JPEG + b"-worse")

    incident = _incident(db, first["incident_id"])
    assert _count(db) == 1
    assert (incident.detection_count, incident.confidence_score) == (3, 0.80)
    assert evidence.path_of(incident.evidence_uri).read_bytes() == JPEG + b"-best"


def test_violence_is_a_separate_incident_from_fire(detect, db):
    fire = detect("FIRE", 0.80)
    violence = detect("VIOLENCE", 0.90, people_close=True)  # otherwise the open fire hides it
    assert violence["result"] == "created"
    assert violence["incident_id"] != fire["incident_id"]


def test_database_allows_only_one_open_fire_or_smoke_incident_per_source(detect, db, camera):
    detect("FIRE", 0.80)
    current = now()
    db.add(Incident(source_type="CAMERA", camera_id=camera.camera_id, event_type="SMOKE", confidence_score=0.9,
                    severity="MEDIUM", location="x", status="PENDING_REVIEW", detected_at=current,
                    last_seen_at=current))
    with pytest.raises(IntegrityError):
        db.commit()


def test_detections_from_uploaded_videos_work_the_same(client, db, make_user):
    security = make_user(Role.SECURITY)
    upload = VideoUpload(uploaded_by=security.user_id, file_name="clip.mp4", storage_uri="x",
                         location="Library entrance")
    db.add(upload)
    db.commit()
    body = {"source_type": "UPLOAD", "upload_id": str(upload.upload_id), "event_type": "VIOLENCE", "people_count": 2,
            "confidence": 0.9}

    response = client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).json()

    incident = _incident(db, response["incident_id"])
    assert (incident.source_type, incident.location) == ("UPLOAD", "Library entrance")


# ---------- change 1: FIRE and SMOKE are one incident ----------

def test_smoke_then_fire_becomes_one_fire_incident(detect, db):
    smoke = detect("SMOKE", 0.90, image=JPEG + b"-smoke")
    fire = detect("FIRE", 0.40, image=JPEG + b"-fire")

    assert fire == {"result": "upgraded_to_fire", "incident_id": smoke["incident_id"]}
    incident = _incident(db, smoke["incident_id"])
    assert (incident.event_type, incident.severity) == ("FIRE", "HIGH")
    assert incident.confidence_score == 0.40  # the fire confidence, even though lower
    assert evidence.path_of(incident.evidence_uri).read_bytes() == JPEG + b"-fire"
    assert _count(db) == 1


def test_fire_then_smoke_only_refreshes_the_times(detect, db):
    fire = detect("FIRE", 0.60)
    before = _incident(db, fire["incident_id"])
    seen_before = before.last_seen_at

    result = detect("SMOKE", 0.95)

    incident = _incident(db, fire["incident_id"])
    assert result == {"result": "updated", "incident_id": fire["incident_id"]}
    assert (incident.event_type, incident.confidence_score, incident.detection_count) == ("FIRE", 0.60, 2)
    assert incident.last_seen_at > seen_before


def test_confirmed_smoke_that_becomes_fire_is_highlighted_and_stays_frozen(detect, db, signed_in, client):
    _, token = signed_in(Role.SECURITY)
    smoke = detect("SMOKE", 0.70, image=JPEG + b"-smoke")
    _confirm(client, token, smoke["incident_id"])

    result = detect("FIRE", 0.95, image=JPEG + b"-fire")

    incident = _incident(db, smoke["incident_id"])
    assert result["result"] == "upgraded_to_fire"
    assert (incident.event_type, incident.severity, incident.priority) == ("FIRE", "HIGH", "URGENT")
    assert incident.confidence_score == 0.70  # frozen
    assert evidence.path_of(incident.evidence_uri).read_bytes() == JPEG + b"-smoke"  # frozen
    assert incident.status == "CONFIRMED"


def test_upgrade_to_fire_never_lowers_a_severity_security_raised(detect, db, signed_in, client):
    _, token = signed_in(Role.SECURITY)
    smoke = detect("SMOKE", 0.70)
    client.patch(f"/safety/incidents/{smoke['incident_id']}/severity", headers=bearer(token),
                 json={"severity": "CRITICAL"})
    detect("FIRE", 0.90)
    assert _incident(db, smoke["incident_id"]).severity == "CRITICAL"


# ---------- frozen evidence and cooldown ----------

def test_after_confirm_only_the_times_and_count_change(detect, db, signed_in, client):
    _, token = signed_in(Role.SECURITY)
    fire = detect("FIRE", 0.60, image=JPEG + b"-reviewed")
    _confirm(client, token, fire["incident_id"])

    detect("FIRE", 0.99, image=JPEG + b"-later")

    incident = _incident(db, fire["incident_id"])
    assert (incident.confidence_score, incident.detection_count) == (0.60, 2)
    assert evidence.path_of(incident.evidence_uri).read_bytes() == JPEG + b"-reviewed"


def test_detections_are_ignored_during_the_cooldown_after_dismissal(detect, db, signed_in, client):
    _, token = signed_in(Role.SECURITY)
    fire = detect("FIRE", 0.80)
    client.post(f"/safety/incidents/{fire['incident_id']}/dismiss", headers=bearer(token),
                json={"reason": "Candle on a cake"})

    assert detect("FIRE", 0.90)["result"] == "ignored_cooldown"
    assert detect("SMOKE", 0.35)["result"] == "ignored_cooldown"

    # Ten minutes later a still-burning fire opens a new incident
    db.execute(update(Incident).values(closed_at=now() - timedelta(seconds=599)))
    db.commit()
    assert detect("FIRE", 0.90)["result"] == "ignored_cooldown"
    db.execute(update(Incident).values(closed_at=now() - timedelta(seconds=601)))
    db.commit()
    again = detect("FIRE", 0.90)
    assert again["result"] == "created" and again["incident_id"] != fire["incident_id"]


def test_fire_after_dismissed_smoke_is_reported_at_once(detect, signed_in, client):
    _, token = signed_in(Role.SECURITY)
    smoke = detect("SMOKE", 0.80)
    client.post(f"/safety/incidents/{smoke['incident_id']}/dismiss", headers=bearer(token), json={"reason": "Steam"})
    assert detect("SMOKE", 0.80)["result"] == "ignored_cooldown"
    assert detect("FIRE", 0.80)["result"] == "created"


def test_after_a_closed_incident_a_camera_is_quiet_for_one_minute(detect, db, signed_in, client):
    _, token = signed_in(Role.SECURITY)
    fire = detect("FIRE", 0.80)
    _confirm(client, token, fire["incident_id"])
    for step, body in (("respond", {}), ("close", {"final_outcome": "Put out"})):
        response = client.post(f"/safety/incidents/{fire['incident_id']}/{step}", headers=bearer(token), json=body)
        assert response.status_code == 200, response.text
    assert detect("FIRE", 0.90)["result"] == "ignored_cooldown"
    db.execute(update(Incident).values(closed_at=now() - timedelta(seconds=61)))
    db.commit()
    assert detect("FIRE", 0.90)["result"] == "created"


def test_bad_evidence_image_is_refused(client, camera):
    body = {"source_type": "CAMERA", "camera_id": str(camera.camera_id), "event_type": "FIRE",
            "confidence": 0.9, "image_base64": base64.b64encode(b"not an image").decode()}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).status_code == 422
