"""Sessions: 30-minute inactivity timeout, 12-hour maximum, logout, website check."""
from datetime import timedelta

from sqlalchemy import update

from app.core.models import AuthSession, Role
from app.core.service import now
from tests.conftest import bearer, login


def _signed_in(client, make_user, role=Role.STUDENT, site="campus") -> str:
    user = make_user(role)
    return login(client, site, user.email).json()["access_token"]


def _set_session_times(db, **times):
    db.execute(update(AuthSession).values(**times))
    db.commit()


def test_request_without_token_is_refused(client):
    assert client.get("/auth/campus/me").status_code == 401


def test_made_up_token_is_refused(client):
    assert client.get("/auth/campus/me", headers=bearer("not-a-real-token")).status_code == 401


def test_session_expires_after_30_minutes_without_activity(client, db, make_user):
    token = _signed_in(client, make_user)
    _set_session_times(db, last_activity_at=now() - timedelta(minutes=31))

    response = client.get("/auth/campus/me", headers=bearer(token))

    assert response.status_code == 401
    assert db.query(AuthSession).count() == 0  # the expired session is deleted


def test_activity_keeps_the_session_alive(client, db, make_user):
    token = _signed_in(client, make_user)
    _set_session_times(db, last_activity_at=now() - timedelta(minutes=29))

    assert client.get("/auth/campus/me", headers=bearer(token)).status_code == 200
    db.expire_all()
    session = db.query(AuthSession).one()
    assert now() - session.last_activity_at < timedelta(minutes=1)  # timer restarted


def test_session_ends_after_12_hours_even_if_active(client, db, make_user):
    token = _signed_in(client, make_user)
    _set_session_times(db, issued_at=now() - timedelta(hours=12, minutes=1), last_activity_at=now())

    assert client.get("/auth/campus/me", headers=bearer(token)).status_code == 401


def test_logout_ends_the_session(client, make_user):
    token = _signed_in(client, make_user)

    assert client.post("/auth/campus/logout", headers=bearer(token)).status_code == 204
    assert client.get("/auth/campus/me", headers=bearer(token)).status_code == 401


def test_campus_session_is_refused_on_safety_routes(client, make_user):
    token = _signed_in(client, make_user, Role.PROFESSOR, "campus")
    assert client.get("/auth/safety/me", headers=bearer(token)).status_code == 403


def test_safety_session_is_refused_on_campus_routes(client, make_user):
    token = _signed_in(client, make_user, Role.SECURITY, "safety")
    assert client.get("/auth/campus/me", headers=bearer(token)).status_code == 403


def test_deactivated_user_loses_their_open_session(client, db, make_user):
    user = make_user(Role.STUDENT)
    token = login(client, "campus", user.email).json()["access_token"]
    user.active = False
    db.commit()

    assert client.get("/auth/campus/me", headers=bearer(token)).status_code == 401
