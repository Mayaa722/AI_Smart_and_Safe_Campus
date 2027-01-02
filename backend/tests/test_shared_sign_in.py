"""One sign-in page for everybody: the role decides which website the session opens, and nothing more."""
import pytest
from sqlalchemy import select

from app.core.models import AuditLog, Role
from app.core.router import LOGIN_ERROR
from app.database import SessionLocal
from tests.conftest import OTHER_SITE, PASSWORD, SITE_OF, bearer


def sign_in(client, email, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


@pytest.mark.parametrize("role", list(Role))
def test_every_role_opens_its_own_website_and_not_the_other(client, make_user, role):
    user = make_user(role)
    site = SITE_OF[role]

    response = sign_in(client, user.email.upper())

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == role.value
    headers = bearer(body["access_token"])
    assert client.get(f"/auth/{site}/me", headers=headers).status_code == 200
    assert client.get(f"/auth/{OTHER_SITE[site]}/me", headers=headers).status_code in (401, 403)
    with SessionLocal() as db:
        entry = db.scalar(select(AuditLog).where(AuditLog.action == "LOGIN"))
        assert entry.details["website"] == site


def test_a_student_gets_no_security_page_and_security_gets_no_professor_page(client, make_user):
    student = sign_in(client, make_user(Role.STUDENT).email).json()["access_token"]
    guard = sign_in(client, make_user(Role.SECURITY).email).json()["access_token"]

    assert client.get("/test/safety/security-only", headers=bearer(student)).status_code in (401, 403)
    assert client.get("/test/campus/professor-only", headers=bearer(student)).status_code == 403
    assert client.get("/test/campus/professor-only", headers=bearer(guard)).status_code in (401, 403)
    assert client.get("/test/safety/security-only", headers=bearer(guard)).status_code == 200


def test_all_failures_give_the_same_answer(client, make_user):
    user = make_user(Role.SECURITY)
    inactive = make_user(Role.STUDENT, active=False)

    answers = [sign_in(client, "nobody@campus.test"), sign_in(client, user.email, "wrong-password"),
               sign_in(client, inactive.email)]

    assert {a.status_code for a in answers} == {401}
    assert {a.json()["detail"] for a in answers} == {LOGIN_ERROR}


def test_failures_here_and_on_the_old_page_count_together(client, make_user):
    from app.config import settings
    user = make_user(Role.CLINIC)
    for n in range(settings.login_max_failures):
        page = "/auth/login" if n % 2 else "/auth/safety/login"
        assert client.post(page, json={"email": user.email, "password": "wrong-password"}).status_code == 401

    assert sign_in(client, user.email).status_code == 429
    assert sign_in(client, "nobody@campus.test", "x").status_code in (401, 429)


def test_a_request_that_meets_a_sign_out_is_refused_and_is_no_server_error(client, signed_in, monkeypatch):
    """A page still asks for something while the user signs out: the session disappears between the two steps."""
    from sqlalchemy import delete
    from app.core import service
    from app.core.models import AuthSession
    _, token = signed_in(Role.SECURITY)
    real = service.now

    def sign_out_meanwhile():
        with SessionLocal() as other:
            other.execute(delete(AuthSession))
            other.commit()
        return real()

    monkeypatch.setattr(service, "now", sign_out_meanwhile)
    assert client.get("/auth/safety/me", headers=bearer(token)).status_code == 401
