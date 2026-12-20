"""Login: every role, wrong password, unknown email, inactive user, wrong website, limits."""
import pytest

from app.core import security
from app.core.models import Role
from app.core.router import LOGIN_ERROR
from app.main import app
from tests.conftest import OTHER_SITE, PASSWORD, SITE_OF, bearer, login


@pytest.mark.parametrize("role", list(Role))
def test_every_role_can_log_in_on_its_own_website(client, make_user, role):
    user = make_user(role)
    site = SITE_OF[role]

    response = login(client, site, user.email)

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == role.value
    assert body["token_type"] == "bearer"
    me = client.get(f"/auth/{site}/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == user.email


@pytest.mark.parametrize("role", list(Role))
def test_every_role_is_refused_on_the_other_website(client, make_user, role):
    user = make_user(role)

    response = login(client, OTHER_SITE[SITE_OF[role]], user.email)

    assert response.status_code == 401
    assert response.json()["detail"] == LOGIN_ERROR


def test_wrong_password_is_refused(client, make_user):
    user = make_user(Role.STUDENT)
    response = login(client, "campus", user.email, "wrong-password")
    assert response.status_code == 401
    assert response.json()["detail"] == LOGIN_ERROR


def test_inactive_user_is_refused_even_with_the_right_password(client, make_user):
    user = make_user(Role.PROFESSOR, active=False)
    response = login(client, "campus", user.email)
    assert response.status_code == 401
    assert response.json()["detail"] == LOGIN_ERROR


def test_all_failures_give_exactly_the_same_answer(client, make_user):
    """Unknown email, wrong password, inactive user and wrong website must look identical."""
    student = make_user(Role.STUDENT)
    inactive = make_user(Role.STUDENT, active=False)
    security_user = make_user(Role.SECURITY)

    answers = [
        login(client, "campus", "nobody@campus.test"),
        login(client, "campus", student.email, "wrong-password"),
        login(client, "campus", inactive.email),
        login(client, "campus", security_user.email),
    ]

    assert {a.status_code for a in answers} == {401}
    assert len({a.text for a in answers}) == 1


def test_unknown_email_still_runs_a_password_check(client, monkeypatch):
    """So the response time does not reveal which accounts exist."""
    calls = []
    real_verify = security._hasher.verify
    monkeypatch.setattr(security._hasher, "verify", lambda *a: calls.append(1) or real_verify(*a))

    login(client, "campus", "nobody@campus.test")

    assert len(calls) == 1


def test_email_is_case_insensitive(client, make_user):
    make_user(Role.STUDENT, email="Mixed.Case@Campus.Test")  # stored in lower case
    response = login(client, "campus", "  MIXED.case@campus.TEST ")
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "mixed.case@campus.test"


def test_repeated_failed_logins_are_blocked(client, make_user):
    user = make_user(Role.STUDENT)
    for _ in range(5):
        assert login(client, "campus", user.email, "wrong-password").status_code == 401

    # Blocked now, even with the right password
    response = login(client, "campus", user.email)
    assert response.status_code == 429


def test_failed_logins_for_unknown_emails_are_counted_too(client):
    for _ in range(5):
        assert login(client, "campus", "nobody@campus.test").status_code == 401
    assert login(client, "campus", "nobody@campus.test").status_code == 429


def test_there_is_no_public_sign_up_route():
    paths = " ".join(app.openapi()["paths"]).lower()
    assert "register" not in paths and "signup" not in paths and "sign-up" not in paths
