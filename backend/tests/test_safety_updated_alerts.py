"""Updated alerts: Security can send a new alert for a confirmed incident without changing
its state; the older alert is marked as replaced; smoke that becomes fire after
confirmation gives Security a ready draft that is never sent automatically."""
import pytest
from sqlalchemy import func, select

from app.core.models import AuditLog, Role
from app.safety.models import Alert, AlertDelivery, Incident
from tests.conftest import bearer
from tests.test_safety_live import connect

FIRE_TEXT = ("Fire reported at Building B, floor 2. If you are in or near Building B, floor 2, leave now by the "
             "nearest safe exit. Do not use the lifts. Go to the assembly point and follow security staff "
             "instructions. Everyone else, stay away from this area.")


@pytest.fixture
def security(signed_in):
    return signed_in(Role.SECURITY)[1]


def post(client, token, path, json=None):
    return client.post(path, headers=bearer(token), json=json)


def confirm(client, token, incident_id):
    return post(client, token, f"/safety/incidents/{incident_id}/confirm",
                {"action_type": "AVOID_AREA", "instructions": "Smoke reported. Stay away."}).json()["alert_id"]


def update_alert(client, token, incident_id, instructions="Fire reported. Leave now."):
    return post(client, token, f"/safety/incidents/{incident_id}/alerts",
                {"action_type": "EVACUATE", "instructions": instructions})


def _state_changes(db) -> int:
    return db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "INCIDENT_STATUS_CHANGED"))


@pytest.mark.parametrize("state", ["CONFIRMED", "MEDICAL_RESPONSE", "RESPONDING"])
def test_updated_alert_is_allowed_after_confirmation(client, db, detect, security, make_user, state):
    students = [make_user(Role.STUDENT), make_user(Role.PROFESSOR)]
    make_user(Role.STUDENT, active=False)
    incident_id = detect("SMOKE", 0.7)["incident_id"]
    first = confirm(client, security, incident_id)
    if state == "MEDICAL_RESPONSE":
        post(client, security, f"/safety/incidents/{incident_id}/medical-request", {})
    if state == "RESPONDING":
        post(client, security, f"/safety/incidents/{incident_id}/respond")
    db.expire_all()
    changes_before = _state_changes(db)

    response = update_alert(client, security, incident_id)

    assert response.status_code == 200, response.text
    new_id = response.json()["alert_id"]
    db.expire_all()
    assert db.get(Incident, incident_id).status == state  # state unchanged
    assert _state_changes(db) == changes_before
    assert str(db.get(Alert, first).replaced_by_alert_id) == new_id
    recipients = set(db.scalars(select(AlertDelivery.user_id).where(AlertDelivery.alert_id == new_id)))
    assert recipients == {u.user_id for u in students}
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "ALERT_UPDATED"))
    assert entry.details["replaces"] == first and entry.details["recipients"] == 2


@pytest.mark.parametrize("state", ["PENDING_REVIEW", "FOOTAGE_REVIEW", "DISMISSED", "CLOSED", "LOGGED"])
def test_updated_alert_is_refused_in_other_states(client, detect, security, state):
    if state == "LOGGED":
        incident_id = detect("SMOKE", 0.35)["incident_id"]
    else:
        incident_id = detect("FIRE", 0.9)["incident_id"]
    if state == "FOOTAGE_REVIEW":
        post(client, security, f"/safety/incidents/{incident_id}/footage-review")
    if state == "DISMISSED":
        post(client, security, f"/safety/incidents/{incident_id}/dismiss", {"reason": "False alarm"})
    if state == "CLOSED":
        confirm(client, security, incident_id)
        post(client, security, f"/safety/incidents/{incident_id}/respond")
        post(client, security, f"/safety/incidents/{incident_id}/close", {"final_outcome": "Safe."})

    assert update_alert(client, security, incident_id).status_code == 409


@pytest.mark.parametrize("role", [Role.CLINIC, Role.STUDENT, Role.PROFESSOR, Role.THERAPIST])
def test_only_security_can_send_an_updated_alert(client, detect, signed_in, security, role):
    incident_id = detect("FIRE", 0.9)["incident_id"]
    confirm(client, security, incident_id)
    _, token = signed_in(role)
    assert update_alert(client, token, incident_id).status_code == 403


def test_updated_alert_needs_instructions(client, detect, security):
    incident_id = detect("FIRE", 0.9)["incident_id"]
    confirm(client, security, incident_id)
    assert update_alert(client, security, incident_id, instructions="   ").status_code == 422


def test_students_see_the_newest_alert_first_and_the_older_one_as_replaced(client, detect, signed_in, security):
    _, student_token = signed_in(Role.STUDENT)
    incident_id = detect("SMOKE", 0.7)["incident_id"]
    first = confirm(client, security, incident_id)
    second = update_alert(client, security, incident_id).json()["alert_id"]

    alerts = client.get("/campus/alerts", headers=bearer(student_token)).json()

    assert [(a["alert_id"], a["replaced"]) for a in alerts] == [(second, False), (first, True)]


def test_connected_student_receives_the_updated_alert_live(client, detect, signed_in, security):
    _, student_token = signed_in(Role.STUDENT)
    incident_id = detect("SMOKE", 0.7)["incident_id"]
    ws, socket = connect(client, "/ws/campus", student_token)
    confirm(client, security, incident_id)
    assert socket.receive_json()["type"] == "ALERT"

    second = update_alert(client, security, incident_id).json()["alert_id"]

    message = socket.receive_json()
    assert (message["type"], message["data"]["alert_id"], message["data"]["replaced"]) == ("ALERT", second, False)
    ws.__exit__(None, None, None)


def test_confirmed_smoke_that_becomes_fire_gives_security_a_draft_but_sends_nothing(client, db, detect,
                                                                                     signed_in, security):
    incident_id = detect("SMOKE", 0.7)["incident_id"]
    confirm(client, security, incident_id)
    _, watcher = signed_in(Role.SECURITY)
    ws, socket = connect(client, "/ws/safety", watcher)

    detect("FIRE", 0.9)

    message = socket.receive_json()
    assert message["type"] == "INCIDENT_UPGRADED"
    assert message["data"]["suggested_alert"] == {"action_type": "EVACUATE", "instructions": FIRE_TEXT}
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Alert)) == 1  # nothing sent automatically
    ws.__exit__(None, None, None)


def test_no_draft_when_smoke_becomes_fire_before_confirmation(client, detect, signed_in):
    _, watcher = signed_in(Role.SECURITY)
    ws, socket = connect(client, "/ws/safety", watcher)
    detect("SMOKE", 0.7)
    assert socket.receive_json()["type"] == "INCIDENT_NEW"

    detect("FIRE", 0.9)

    message = socket.receive_json()
    assert message["type"] == "INCIDENT_UPGRADED" and "suggested_alert" not in message["data"]
    ws.__exit__(None, None, None)
