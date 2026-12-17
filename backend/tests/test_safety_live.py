"""Live updates: WebSocket sign-in rules, alerts to connected and offline users,
FAILED after 3 failed sends, Security and Clinic events, all clear."""
import asyncio
import time
from datetime import timedelta

import pytest
from sqlalchemy import update
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.core.models import AuthSession, Role
from app.core.service import now
from app.safety import live
from app.safety.models import AlertDelivery
from tests.conftest import bearer, wait_until


def connect(client, path, token):
    ws = client.websocket_connect(path)
    socket = ws.__enter__()
    socket.send_json({"type": "auth", "token": token})
    assert socket.receive_json() == {"type": "READY"}
    return ws, socket


def confirm(client, token, incident_id):
    return client.post(f"/safety/incidents/{incident_id}/confirm", headers=bearer(token),
                       json={"action_type": "EVACUATE", "instructions": "Leave the building now."}).json()


def _delivery(db, alert_id, user_id):
    db.expire_all()
    return db.get(AlertDelivery, (alert_id, user_id))


# ---------- sign-in rules ----------

def test_token_in_the_url_is_refused(client, signed_in):
    _, token = signed_in(Role.STUDENT)
    with client.websocket_connect(f"/ws/campus?token={token}") as socket:
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 1008


def test_socket_closes_when_no_sign_in_message_arrives(client, monkeypatch):
    monkeypatch.setattr(settings, "ws_auth_timeout_seconds", 0.2)
    with client.websocket_connect("/ws/campus") as socket:
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 1008


def test_campus_session_cannot_open_the_safety_socket(client, signed_in):
    _, token = signed_in(Role.STUDENT)
    with client.websocket_connect("/ws/safety") as socket:
        socket.send_json({"type": "auth", "token": token})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()


def test_open_socket_does_not_count_as_activity(client, db, signed_in, monkeypatch):
    monkeypatch.setattr(settings, "ws_session_recheck_seconds", 0.1)
    _, token = signed_in(Role.STUDENT)
    db.expire_all()
    before = db.query(AuthSession).one().last_activity_at
    ws, socket = connect(client, "/ws/campus", token)

    time.sleep(0.5)  # several session re-checks happen

    db.expire_all()
    assert db.query(AuthSession).one().last_activity_at == before
    ws.__exit__(None, None, None)


def test_socket_closes_when_the_session_expires(client, db, signed_in, monkeypatch):
    monkeypatch.setattr(settings, "ws_session_recheck_seconds", 0.1)
    _, token = signed_in(Role.STUDENT)
    ws, socket = connect(client, "/ws/campus", token)

    db.execute(update(AuthSession).values(last_activity_at=now() - timedelta(minutes=31)))
    db.commit()

    assert socket.receive_json() == {"type": "SESSION_EXPIRED"}
    with pytest.raises(WebSocketDisconnect):
        socket.receive_json()
    ws.__exit__(None, None, None)


# ---------- campus alerts ----------

def test_connected_student_receives_the_alert_live(client, db, detect, signed_in):
    student, student_token = signed_in(Role.STUDENT)
    _, security_token = signed_in(Role.SECURITY)
    ws, socket = connect(client, "/ws/campus", student_token)

    alert_id = confirm(client, security_token, detect("FIRE", 0.9)["incident_id"])["alert_id"]

    message = socket.receive_json()
    assert message["type"] == "ALERT" and message["data"]["alert_id"] == alert_id
    assert "confidence_score" not in message["data"]
    assert wait_until(lambda: _delivery(db, alert_id, student.user_id).delivery_status == "DELIVERED")
    ws.__exit__(None, None, None)


def test_offline_user_stays_pending_then_gets_it_on_connect(client, db, detect, signed_in):
    professor, professor_token = signed_in(Role.PROFESSOR)
    _, security_token = signed_in(Role.SECURITY)
    alert_id = confirm(client, security_token, detect("FIRE", 0.9)["incident_id"])["alert_id"]

    asyncio.run(live.push_pending())  # a retry round while the professor is offline
    delivery = _delivery(db, alert_id, professor.user_id)
    assert (delivery.delivery_status, delivery.attempts) == ("PENDING", 0)

    ws, socket = connect(client, "/ws/campus", professor_token)
    assert socket.receive_json()["data"]["alert_id"] == alert_id
    assert wait_until(lambda: _delivery(db, alert_id, professor.user_id).delivery_status == "DELIVERED")
    ws.__exit__(None, None, None)


class _BrokenConnection:
    """A connected user whose socket fails on every send."""

    def __init__(self, user_id):
        self.user_id = user_id

    def connected_users(self, website):
        return {self.user_id}

    async def send_to_user(self, website, user_id, message):
        return False


def test_failed_only_after_three_failed_sends_to_a_connected_user(client, db, detect, signed_in, monkeypatch):
    student, _ = signed_in(Role.STUDENT)
    _, security_token = signed_in(Role.SECURITY)
    alert_id = confirm(client, security_token, detect("FIRE", 0.9)["incident_id"])["alert_id"]
    monkeypatch.setattr(live, "manager", _BrokenConnection(student.user_id))
    monkeypatch.setattr(settings, "alert_retry_seconds", 0)

    for expected in ("PENDING", "PENDING", "FAILED"):
        asyncio.run(live.push_pending())
        assert _delivery(db, alert_id, student.user_id).delivery_status == expected
    assert _delivery(db, alert_id, student.user_id).attempts == 3


def test_all_clear_is_sent_when_the_incident_closes(client, detect, signed_in):
    _, student_token = signed_in(Role.STUDENT)
    _, security_token = signed_in(Role.SECURITY)
    incident_id = detect("SMOKE", 0.8)["incident_id"]
    ws, socket = connect(client, "/ws/campus", student_token)
    confirm(client, security_token, incident_id)
    assert socket.receive_json()["type"] == "ALERT"

    client.post(f"/safety/incidents/{incident_id}/respond", headers=bearer(security_token))
    client.post(f"/safety/incidents/{incident_id}/close", headers=bearer(security_token),
                json={"final_outcome": "Area safe."})

    message = socket.receive_json()
    assert message["type"] == "ALL_CLEAR"
    assert message["data"]["message"].startswith("All clear: the incident at Building B, floor 2 is over.")
    ws.__exit__(None, None, None)


# ---------- Security and Clinic ----------

def test_security_is_told_live_about_new_and_upgraded_incidents(client, detect, signed_in):
    _, security_token = signed_in(Role.SECURITY)
    ws, socket = connect(client, "/ws/safety", security_token)

    incident_id = detect("SMOKE", 0.7)["incident_id"]
    new = socket.receive_json()
    detect("FIRE", 0.9)
    upgraded = socket.receive_json()

    assert (new["type"], new["data"]["incident_id"]) == ("INCIDENT_NEW", incident_id)
    assert (upgraded["type"], upgraded["data"]["event_type"]) == ("INCIDENT_UPGRADED", "FIRE")
    ws.__exit__(None, None, None)


def test_clinic_gets_medical_requests_but_not_incident_details(client, detect, signed_in):
    _, security_token = signed_in(Role.SECURITY)
    _, clinic_token = signed_in(Role.CLINIC)
    ws, socket = connect(client, "/ws/safety", clinic_token)

    incident_id = detect("VIOLENCE", 0.9)["incident_id"]  # INCIDENT_NEW: Security only
    confirm(client, security_token, incident_id)
    client.post(f"/safety/incidents/{incident_id}/medical-request", headers=bearer(security_token), json={})

    message = socket.receive_json()  # the first thing the clinic receives
    assert message["type"] == "MEDICAL_REQUEST_NEW"
    assert message["data"]["incident_id"] == incident_id
    ws.__exit__(None, None, None)
