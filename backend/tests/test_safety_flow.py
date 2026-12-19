"""Security and Clinic actions through the API: the full lifecycle, refused moves,
required fields, who may do what, alerts to students and professors, escalation."""
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.models import AuditLog, Role
from app.core.service import now
from app.safety import service
from app.safety.models import AlertDelivery, Incident
from tests.conftest import JPEG, bearer


@pytest.fixture
def security(signed_in):
    return signed_in(Role.SECURITY)[1]


@pytest.fixture
def clinic(signed_in):
    return signed_in(Role.CLINIC)[1]


def post(client, token, path, json=None):
    return client.post(path, headers=bearer(token), json=json)


def confirm(client, token, incident_id, **extra):
    return post(client, token, f"/safety/incidents/{incident_id}/confirm",
                {"action_type": "EVACUATE", "instructions": "Leave the building now.", **extra})


def _status(db, incident_id) -> str:
    db.expire_all()
    return db.get(Incident, incident_id).status


# ---------- full lifecycle ----------

def test_full_lifecycle_without_medical_need_is_audited_step_by_step(client, db, detect, security):
    incident_id = detect("FIRE", 0.9)["incident_id"]

    assert post(client, security, f"/safety/incidents/{incident_id}/footage-review").status_code == 200
    assert post(client, security, f"/safety/incidents/{incident_id}/footage-reviewed").status_code == 200
    assert confirm(client, security, incident_id).status_code == 200
    assert post(client, security, f"/safety/incidents/{incident_id}/respond").status_code == 200
    closed = post(client, security, f"/safety/incidents/{incident_id}/close", {"final_outcome": "Fire put out."})
    assert closed.status_code == 200

    db.expire_all()
    incident = db.get(Incident, incident_id)
    assert (incident.status, incident.final_outcome) == ("CLOSED", "Fire put out.")
    moves = [(a.details["from"], a.details["to"]) for a in db.scalars(
        select(AuditLog).where(AuditLog.action == "INCIDENT_STATUS_CHANGED").order_by(AuditLog.timestamp))]
    assert moves == [("DETECTED", "PENDING_REVIEW"), ("PENDING_REVIEW", "FOOTAGE_REVIEW"),
                     ("FOOTAGE_REVIEW", "PENDING_REVIEW"), ("PENDING_REVIEW", "CONFIRMED"),
                     ("CONFIRMED", "RESPONDING"), ("RESPONDING", "CLOSED")]


def test_medical_branch_goes_through_the_clinic(client, db, detect, security, clinic):
    incident_id = detect("VIOLENCE", 0.9)["incident_id"]
    confirm(client, security, incident_id)

    request = post(client, security, f"/safety/incidents/{incident_id}/medical-request", {}).json()
    assert _status(db, incident_id) == "MEDICAL_RESPONSE"
    assert request["location"] == "Building B, floor 2" and request["status"] == "PENDING"

    path = f"/safety/medical-requests/{request['request_id']}/status"
    assert post(client, clinic, path, {"status": "ACKNOWLEDGED"}).status_code == 200
    assert post(client, clinic, path, {"status": "DISPATCHED"}).status_code == 200
    assert post(client, clinic, path, {"status": "HANDLED"}).status_code == 422  # outcome required
    handled = post(client, clinic, path, {"status": "HANDLED", "clinical_outcome": "Minor injury treated."})

    assert handled.status_code == 200
    assert _status(db, incident_id) == "RESPONDING"  # moved automatically
    assert post(client, security, f"/safety/incidents/{incident_id}/close",
                {"final_outcome": "Area safe."}).status_code == 200


# ---------- refused moves and required fields ----------

def test_moves_that_sm_s01_does_not_allow_are_refused(client, db, detect, security, clinic):
    incident_id = detect("FIRE", 0.9)["incident_id"]
    post(client, security, f"/safety/incidents/{incident_id}/footage-review")

    # Strict: confirm only from PENDING_REVIEW, not from FOOTAGE_REVIEW
    assert confirm(client, security, incident_id).status_code == 409
    assert post(client, security, f"/safety/incidents/{incident_id}/close", {"final_outcome": "x"}).status_code == 409
    post(client, security, f"/safety/incidents/{incident_id}/footage-reviewed")
    confirm(client, security, incident_id)
    assert post(client, security, f"/safety/incidents/{incident_id}/dismiss", {"reason": "x"}).status_code == 409
    assert post(client, security, f"/safety/incidents/{incident_id}/close", {"final_outcome": "x"}).status_code == 409

    request = post(client, security, f"/safety/incidents/{incident_id}/medical-request", {}).json()
    skip = post(client, clinic, f"/safety/medical-requests/{request['request_id']}/status",
                {"status": "HANDLED", "clinical_outcome": "x"})
    assert skip.status_code == 409  # medical requests move one step at a time


def test_dismiss_needs_a_reason_and_close_needs_an_outcome(client, detect, security):
    incident_id = detect("FIRE", 0.9)["incident_id"]
    assert post(client, security, f"/safety/incidents/{incident_id}/dismiss", {"reason": "   "}).status_code == 422
    confirm(client, security, incident_id)
    post(client, security, f"/safety/incidents/{incident_id}/respond")
    assert post(client, security, f"/safety/incidents/{incident_id}/close",
                {"final_outcome": " "}).status_code == 422


def test_dismissing_records_the_reason(client, db, detect, security):
    incident_id = detect("SMOKE", 0.7)["incident_id"]
    post(client, security, f"/safety/incidents/{incident_id}/dismiss", {"reason": "Steam from the kitchen"})
    db.expire_all()
    incident = db.get(Incident, incident_id)
    assert (incident.status, incident.dismissal_reason) == ("DISMISSED", "Steam from the kitchen")
    assert incident.closed_at is not None


def test_severity_can_change_during_review_only(client, detect, security):
    incident_id = detect("SMOKE", 0.7)["incident_id"]
    path = f"/safety/incidents/{incident_id}/severity"
    assert client.patch(path, headers=bearer(security), json={"severity": "HIGH"}).json()["severity"] == "HIGH"
    confirm(client, security, incident_id)
    assert client.patch(path, headers=bearer(security), json={"severity": "LOW"}).status_code == 422


# ---------- who may do what ----------

@pytest.mark.parametrize("role", [Role.CLINIC, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST])
def test_only_security_can_review_confirm_dismiss_and_close(client, detect, signed_in, role):
    incident_id = detect("FIRE", 0.9)["incident_id"]
    _, token = signed_in(role)
    for path, body in [("footage-review", None), ("dismiss", {"reason": "x"}),
                       ("confirm", {"action_type": "EVACUATE", "instructions": "x"}),
                       ("respond", None), ("close", {"final_outcome": "x"})]:
        assert post(client, token, f"/safety/incidents/{incident_id}/{path}", body).status_code == 403, path
    assert client.get("/safety/incidents", headers=bearer(token)).status_code == 403


@pytest.mark.parametrize("role", [Role.SECURITY, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST])
def test_only_clinic_can_update_medical_requests(client, detect, signed_in, security, role):
    incident_id = detect("FIRE", 0.9)["incident_id"]
    confirm(client, security, incident_id)
    request = post(client, security, f"/safety/incidents/{incident_id}/medical-request", {}).json()
    _, token = signed_in(role)
    response = post(client, token, f"/safety/medical-requests/{request['request_id']}/status",
                    {"status": "ACKNOWLEDGED"})
    assert response.status_code == 403


@pytest.mark.parametrize("role, expected", [
    (Role.SECURITY, 200), (Role.CLINIC, 403), (Role.STUDENT, 403), (Role.PROFESSOR, 403)])
def test_evidence_image_needs_a_security_login(client, detect, signed_in, role, expected):
    incident_id = detect("FIRE", 0.9, image=JPEG)["incident_id"]
    _, token = signed_in(role)
    response = client.get(f"/safety/incidents/{incident_id}/evidence", headers=bearer(token))
    assert response.status_code == expected
    if expected == 200:
        assert response.content == JPEG
    assert client.get(f"/safety/incidents/{incident_id}/evidence").status_code == 401


def test_clinic_sees_medical_requests_without_confidence_or_evidence(client, detect, security, clinic):
    incident_id = detect("FIRE", 0.9, image=JPEG)["incident_id"]
    confirm(client, security, incident_id)
    post(client, security, f"/safety/incidents/{incident_id}/medical-request", {"location": "Gate 3"})

    requests = client.get("/safety/medical-requests", headers=bearer(clinic)).json()

    assert [r["location"] for r in requests] == ["Gate 3"]
    assert not any(key in requests[0] for key in ("confidence_score", "evidence_uri", "has_evidence"))


# ---------- campus alerts ----------

def test_confirm_alerts_exactly_the_active_students_and_professors(client, db, detect, signed_in, make_user,
                                                                   security):
    students = [make_user(Role.STUDENT) for _ in range(2)]
    professor = make_user(Role.PROFESSOR)
    make_user(Role.STUDENT, active=False)
    for role in (Role.THERAPIST, Role.CLINIC):
        make_user(role)
    incident_id = detect("FIRE", 0.9)["incident_id"]

    alert_id = confirm(client, security, incident_id).json()["alert_id"]

    recipients = set(db.scalars(select(AlertDelivery.user_id).where(AlertDelivery.alert_id == alert_id)))
    assert recipients == {s.user_id for s in students} | {professor.user_id}
    counts = client.get(f"/safety/alerts/{alert_id}/deliveries", headers=bearer(security)).json()
    assert counts == {"PENDING": 3, "DELIVERED": 0, "FAILED": 0, "acknowledged": 0, "total": 3}


def test_student_sees_the_alert_without_confidence_or_evidence(client, db, detect, signed_in, security):
    student, token = signed_in(Role.STUDENT)
    incident_id = detect("FIRE", 0.9, image=JPEG)["incident_id"]
    alert_id = confirm(client, security, incident_id).json()["alert_id"]

    alerts = client.get("/campus/alerts", headers=bearer(token)).json()

    assert [a["alert_id"] for a in alerts] == [alert_id]
    assert set(alerts[0]) == {"alert_id", "event_type", "location", "action_type", "instructions", "sent_at",
                              "replaced", "acknowledged"}
    db.expire_all()
    assert db.get(AlertDelivery, (alert_id, student.user_id)).delivery_status == "DELIVERED"  # opened the site

    assert client.post(f"/campus/alerts/{alert_id}/acknowledge", headers=bearer(token)).status_code == 204
    assert client.get("/campus/alerts", headers=bearer(token)).json()[0]["acknowledged"] is True


def test_therapists_and_safety_staff_cannot_read_campus_alerts(client, signed_in):
    for role in (Role.THERAPIST, Role.SECURITY):
        _, token = signed_in(role)
        assert client.get("/campus/alerts", headers=bearer(token)).status_code == 403


def test_closed_incidents_leave_the_active_alert_list(client, detect, signed_in, security):
    _, token = signed_in(Role.PROFESSOR)
    incident_id = detect("FIRE", 0.9)["incident_id"]
    confirm(client, security, incident_id)
    post(client, security, f"/safety/incidents/{incident_id}/respond")
    post(client, security, f"/safety/incidents/{incident_id}/close", {"final_outcome": "Safe."})
    assert client.get("/campus/alerts", headers=bearer(token)).json() == []


def test_alert_drafts_follow_the_event_type(client, detect, security):
    fire = detect("FIRE", 0.9)["incident_id"]
    draft = client.get(f"/safety/incidents/{fire}/alert-draft", headers=bearer(security)).json()
    assert draft["action_type"] == "EVACUATE"
    assert draft["instructions"] == (
        "Fire reported at Building B, floor 2. If you are in or near Building B, floor 2, leave now by the "
        "nearest safe exit. Do not use the lifts. Go to the assembly point and follow security staff "
        "instructions. Everyone else, stay away from this area.")

    shelter = client.get(f"/safety/incidents/{fire}/alert-draft?action_type=SHELTER_IN_PLACE",
                         headers=bearer(security)).json()
    assert shelter["action_type"] == "SHELTER_IN_PLACE"


# ---------- escalation ----------

def test_incidents_not_reviewed_in_time_become_urgent(db, detect):
    old = detect("FIRE", 0.9)["incident_id"]
    fresh = detect("VIOLENCE", 0.9, people_close=True)["incident_id"]  # otherwise the open fire hides it
    db.execute(update(Incident).where(Incident.incident_id == old)
               .values(detected_at=now() - timedelta(seconds=61)))
    db.commit()

    escalated = service.escalate_overdue()

    assert [e["incident_id"] for e in escalated] == [old]
    db.expire_all()
    assert db.get(Incident, old).priority == "URGENT" and db.get(Incident, old).escalated_at is not None
    assert db.get(Incident, fresh).priority == "NORMAL"
    assert service.escalate_overdue() == []  # only once
