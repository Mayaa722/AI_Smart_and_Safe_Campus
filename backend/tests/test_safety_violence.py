"""Violence (step 2D): borderline scores go to Security with a mark, and the people count of an
uploaded video is shown but never becomes an incident."""
import pytest

from app.config import Settings, settings
from app.core.models import AuditLog, Role
from app.safety import uploads
from app.safety.models import Incident, VideoUpload
from tests.conftest import bearer

FLOOR, ALERT, FAST = 0.37, 0.53, 0.80
NOTE = "Borderline, needs review"


@pytest.fixture
def security(signed_in):
    return signed_in(Role.SECURITY)


@pytest.fixture
def upload_id(client, security, monkeypatch):
    monkeypatch.setattr(uploads, "send_job", lambda upload_id: None)
    return client.post("/safety/uploads", headers=bearer(security[1]), data={"location": "Gym"},
                       files={"file": ("a.mp4", b"video", "video/mp4")}).json()["upload_id"]


def report(client, upload_id, **body):
    from tests.conftest import SERVICE_HEADERS
    return client.post(f"/internal/uploads/{upload_id}/status", json=body, headers=SERVICE_HEADERS)


def shown(client, security, incident_id):
    return client.get(f"/safety/incidents/{incident_id}", headers=bearer(security[1])).json()


def test_default_numbers():
    defaults = {k: f.default for k, f in Settings.model_fields.items()}
    assert [defaults[f"violence_{k}"] for k in ("normal_floor", "alert_threshold", "fast_alert", "0person_override",
                                                "1person_override")] == [FLOOR, ALERT, FAST, 0.80, 0.59]
    assert defaults["crowd_threshold"] == 6


@pytest.mark.parametrize("score, result, note", [
    (0.90, "created", None), (ALERT, "created", None), (ALERT - 0.0001, "created", NOTE),
    (FLOOR, "created", NOTE), (FLOOR - 0.0001, "ignored_below_threshold", None)])
def test_violence_scores(client, db, security, detect, score, result, note):
    answer = detect("VIOLENCE", score, confirmed=True)
    assert answer["result"] == result
    if result != "created":
        assert db.query(Incident).count() == 0
        return
    incident = shown(client, security, answer["incident_id"])
    assert incident["status"] == "PENDING_REVIEW" and incident["review_note"] == note
    assert incident["severity"] == ("MEDIUM" if note else "HIGH")


def test_a_stronger_window_removes_the_borderline_mark(client, security, detect):
    incident_id = detect("VIOLENCE", 0.45)["incident_id"]
    assert shown(client, security, incident_id)["review_note"] == NOTE
    assert detect("VIOLENCE", 0.8) == {"result": "upgraded_from_borderline", "incident_id": incident_id}
    incident = shown(client, security, incident_id)
    assert incident["review_note"] is None and incident["severity"] == "HIGH"


@pytest.mark.parametrize("score, note", [(ALERT, NOTE), (FAST - 0.0001, NOTE), (FAST, None)])
def test_one_window_alone_is_borderline_unless_the_score_is_very_high(client, security, detect, score, note):
    incident = shown(client, security, detect("VIOLENCE", score)["incident_id"])
    assert (incident["review_note"], incident["severity"]) == (note, "MEDIUM" if note else "HIGH")


def test_a_second_window_confirms_even_with_a_lower_score(client, security, detect):
    incident_id = detect("VIOLENCE", 0.70)["incident_id"]
    assert detect("VIOLENCE", 0.60, confirmed=True)["result"] == "upgraded_from_borderline"
    incident = shown(client, security, incident_id)
    assert (incident["review_note"], incident["severity"], incident["confidence_score"]) == (None, "HIGH", 0.70)
    detect("VIOLENCE", 0.75)  # a later single window does not bring the mark back
    assert shown(client, security, incident_id)["review_note"] is None


def test_a_stronger_borderline_score_stays_medium(client, security, detect):
    incident_id = detect("VIOLENCE", 0.43)["incident_id"]
    assert detect("VIOLENCE", 0.47)["result"] == "updated"
    assert shown(client, security, incident_id)["severity"] == "MEDIUM"


def test_a_severity_changed_by_security_is_kept(client, security, detect):
    incident_id = detect("VIOLENCE", 0.45)["incident_id"]
    client.patch(f"/safety/incidents/{incident_id}/severity", headers=bearer(security[1]), json={"severity": "LOW"})
    detect("VIOLENCE", 0.8)
    assert shown(client, security, incident_id)["severity"] == "LOW"


def test_a_confirmed_borderline_incident_is_not_changed(client, security, detect):
    incident_id = detect("VIOLENCE", 0.45)["incident_id"]
    answer = client.post(f"/safety/incidents/{incident_id}/confirm", headers=bearer(security[1]),
                         json={"action_type": "AVOID_AREA", "instructions": "Keep away from the gym."})
    assert answer.status_code == 200, answer.text
    assert detect("VIOLENCE", 0.9)["result"] == "updated"
    incident = shown(client, security, incident_id)
    assert (incident["severity"], incident["confidence_score"]) == ("MEDIUM", 0.45)


# ---------- 0 or 1 person needs a higher score ----------

@pytest.mark.parametrize("people, score, created", [
    (0, 0.7999, False), (0, 0.80, True), (1, 0.5899, False), (1, 0.59, True), (2, FLOOR, True), (5, ALERT, True)])
def test_few_people_need_a_higher_score(db, detect, people, score, created):
    answer = detect("VIOLENCE", score, people_count=people, confirmed=True)
    assert answer["result"] == ("created" if created else "logged_too_few_people")
    assert db.query(Incident).count() == (1 if created else 0)
    assert db.query(AuditLog).filter_by(action="VIOLENCE_TOO_FEW_PEOPLE").count() == (0 if created else 1)


def test_the_score_is_logged_with_its_video_and_time(client, db, upload_id):
    from tests.conftest import SERVICE_HEADERS
    body = {"source_type": "UPLOAD", "upload_id": upload_id, "event_type": "VIOLENCE", "confidence": 0.55,
            "people_count": 1, "video_offset_seconds": 3.07}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).json() == {
        "result": "logged_too_few_people", "incident_id": None}
    row = db.query(AuditLog).filter_by(action="VIOLENCE_TOO_FEW_PEOPLE").one()
    assert (row.entity_type, str(row.entity_id)) == ("upload", upload_id)
    assert row.details == {"confidence": 0.55, "people_count": 1, "video_offset_seconds": 3.07}


def test_too_few_people_cannot_strengthen_an_open_incident(client, security, detect):
    incident_id = detect("VIOLENCE", 0.45)["incident_id"]
    detect("VIOLENCE", 0.75, people_count=0, confirmed=True)
    incident = shown(client, security, incident_id)
    assert (incident["severity"], incident["confidence_score"], incident["detection_count"]) == ("MEDIUM", 0.45, 1)


def test_scores_below_borderline_are_not_logged(db, detect):
    assert detect("VIOLENCE", 0.2, people_count=0)["result"] == "ignored_below_threshold"
    assert db.query(AuditLog).filter_by(action="VIOLENCE_TOO_FEW_PEOPLE").count() == 0


def test_the_people_rule_is_a_setting(detect, monkeypatch):
    monkeypatch.setattr(settings, "violence_1person_override", 0.7)
    assert detect("VIOLENCE", 0.65, people_count=1)["result"] == "logged_too_few_people"
    assert detect("VIOLENCE", 0.70, people_count=1)["result"] == "created"


# ---------- violence while a fire is open at the same place ----------

@pytest.mark.parametrize("score, close, people, created", [
    (0.90, True, 2, True), (0.80, True, 3, True), (0.79, True, 2, False), (0.95, False, 2, False), (0.95, False, 0, False)])
def test_an_open_fire_hides_violence(db, detect, score, close, people, created):
    detect("FIRE", 0.9)
    answer = detect("VIOLENCE", score, people_count=people, people_close=close, confirmed=True)
    assert answer["result"] == ("created" if created else "logged_suppressed_fire_active")
    assert db.query(AuditLog).filter_by(action="VIOLENCE_SUPPRESSED_FIRE_ACTIVE").count() == (0 if created else 1)


def test_hidden_violence_does_not_touch_an_open_violence_incident(client, security, detect):
    incident_id = detect("VIOLENCE", 0.45)["incident_id"]
    detect("FIRE", 0.9)
    detect("VIOLENCE", 0.75, confirmed=True)
    incident = shown(client, security, incident_id)
    assert (incident["confidence_score"], incident["review_note"], incident["detection_count"]) == (0.45, NOTE, 1)


def test_a_dismissed_fire_and_smoke_hide_nothing(client, security, detect):
    fire = detect("FIRE", 0.9)["incident_id"]
    answer = client.post(f"/safety/incidents/{fire}/dismiss", headers=bearer(security[1]), json={"reason": "Candle"})
    assert answer.status_code == 200, answer.text
    assert detect("VIOLENCE", 0.6, confirmed=True)["result"] == "created"


def test_smoke_alone_hides_nothing(detect):
    detect("SMOKE", 0.9)
    assert detect("VIOLENCE", 0.6, confirmed=True)["result"] == "created"


def test_a_fire_somewhere_else_hides_nothing(client, detect, upload_id):
    from tests.conftest import SERVICE_HEADERS
    detect("FIRE", 0.9)  # on the test camera
    body = {"source_type": "UPLOAD", "upload_id": upload_id, "event_type": "VIOLENCE", "confidence": 0.6,
            "people_count": 2, "confirmed": True}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).json()["result"] == "created"


def test_violence_without_a_people_count_is_refused(client, upload_id):
    from tests.conftest import SERVICE_HEADERS
    body = {"source_type": "UPLOAD", "upload_id": upload_id, "event_type": "VIOLENCE", "confidence": 0.95}
    assert client.post("/internal/detections", json=body, headers=SERVICE_HEADERS).status_code == 422


@pytest.mark.parametrize("hazard", ["FIRE", "SMOKE"])
def test_fire_and_smoke_never_need_people(detect, hazard):
    assert detect(hazard, 0.9)["result"] == "created"


def test_weak_fire_is_never_called_borderline(client, security, detect):
    assert shown(client, security, detect("FIRE", 0.30)["incident_id"])["review_note"] is None


def test_security_sees_the_mark_live(client, security, detect):
    from tests.test_safety_live import connect
    ws, socket = connect(client, "/ws/safety", security[1])
    try:
        detect("VIOLENCE", 0.45)
        message = socket.receive_json()
        assert message["type"] == "INCIDENT_NEW" and message["data"]["review_note"] == NOTE
        detect("VIOLENCE", 0.9)
        message = socket.receive_json()
        assert message["type"] == "INCIDENT_UPGRADED"
        assert message["data"]["review_note"] is None and message["data"]["severity"] == "HIGH"
    finally:
        ws.__exit__(None, None, None)


def test_highest_people_count_is_stored_and_never_goes_down(client, db, security, upload_id):
    report(client, upload_id, status="PROCESSING", people_count=4, max_people_count=4)
    report(client, upload_id, status="PROCESSING", people_count=2, max_people_count=3)
    body = report(client, upload_id, status="DONE", max_people_count=4).json()
    assert body["max_people_count"] == 4 and body["crowded"] is False
    assert db.get(VideoUpload, upload_id).max_people_count == 4


@pytest.mark.parametrize("people, crowded", [(5, False), (6, True), (40, True)])
def test_a_crowd_is_shown_but_is_not_an_incident(client, db, security, upload_id, people, crowded):
    report(client, upload_id, status="PROCESSING", people_count=people, max_people_count=people)
    body = client.get(f"/safety/uploads/{upload_id}", headers=bearer(security[1])).json()
    assert body["crowded"] is crowded and body["incidents"] == []
    assert db.query(Incident).count() == 0


def test_crowd_number_is_a_setting(client, security, upload_id, monkeypatch):
    monkeypatch.setattr(settings, "crowd_threshold", 3)
    assert report(client, upload_id, status="PROCESSING", max_people_count=3).json()["crowded"] is True


def test_people_count_is_empty_before_processing(client, security, upload_id):
    body = client.get(f"/safety/uploads/{upload_id}", headers=bearer(security[1])).json()
    assert body["max_people_count"] is None and body["crowded"] is False


def test_people_count_is_shown_live(client, security, upload_id):
    from tests.test_safety_live import connect
    ws, socket = connect(client, "/ws/safety", security[1])
    try:
        report(client, upload_id, status="PROCESSING", people_count=2, max_people_count=7)
        data = socket.receive_json()["data"]
        assert data["people_count"] == 2 and data["max_people_count"] == 7 and data["crowded"] is True
    finally:
        ws.__exit__(None, None, None)


def test_negative_people_count_is_refused(client, upload_id):
    assert report(client, upload_id, status="PROCESSING", people_count=-1).status_code == 422


def test_retry_starts_counting_again(client, security, upload_id):
    report(client, upload_id, status="PROCESSING", max_people_count=9)
    report(client, upload_id, status="FAILED", failure_reason="x")
    body = client.post(f"/safety/uploads/{upload_id}/process", headers=bearer(security[1])).json()
    assert body["max_people_count"] is None
