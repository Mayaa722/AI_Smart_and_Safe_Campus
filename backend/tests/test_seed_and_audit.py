"""Seed script safety, and the audit log (login, failed login, logout, no secrets)."""
import logging

import pytest
from sqlalchemy import func, select, text

from app.config import settings
from app.core.models import AuditLog, Role, User
from app.core.seed import DEMO_USERS, MissingDemoPassword, seed_demo_users
from tests.conftest import PASSWORD, SITE_OF, bearer, login
from tests.test_roles import TEST_PASSWORDS


def test_seed_creates_one_user_per_role(db):
    report = seed_demo_users(db, settings.model_copy(update=TEST_PASSWORDS))
    assert all(line.startswith("created") for line in report)
    roles = db.scalars(select(User.role)).all()
    assert sorted(roles) == sorted(r.value for r in Role)


def test_seed_is_safe_to_run_twice(db):
    test_settings = settings.model_copy(update=TEST_PASSWORDS)
    seed_demo_users(db, test_settings)

    report = seed_demo_users(db, test_settings)

    assert all(line.startswith("exists") for line in report)
    assert db.scalar(select(func.count()).select_from(User)) == len(DEMO_USERS)


def test_seed_stops_if_a_demo_password_is_missing(db):
    broken = settings.model_copy(update={**TEST_PASSWORDS, "demo_password_clinic": ""})

    with pytest.raises(MissingDemoPassword, match="DEMO_PASSWORD_CLINIC"):
        seed_demo_users(db, broken)

    assert db.scalar(select(func.count()).select_from(User)) == 0  # nothing was created


def test_seeded_users_can_log_in(client, db):
    seed_demo_users(db, settings.model_copy(update=TEST_PASSWORDS))
    for role, _, email, _, setting in DEMO_USERS:
        response = login(client, SITE_OF[role], email, TEST_PASSWORDS[setting])
        assert response.status_code == 200, email


def test_login_failed_login_and_logout_are_audited(client, db, make_user):
    user = make_user(Role.STUDENT)
    login(client, "campus", user.email, "wrong-password")
    token = login(client, "campus", user.email).json()["access_token"]
    client.post("/auth/campus/logout", headers=bearer(token))

    actions = db.scalars(select(AuditLog.action).order_by(AuditLog.timestamp)).all()
    assert actions == ["LOGIN_FAILED", "LOGIN", "LOGOUT"]
    for entry in db.scalars(select(AuditLog)).all():
        assert entry.performed_by == user.user_id


def test_passwords_and_tokens_never_reach_the_audit_log_or_server_logs(client, db, make_user, caplog):
    user = make_user(Role.STUDENT)
    caplog.set_level(logging.DEBUG)

    login(client, "campus", user.email, "Wrong-Secret-Value-123")
    token = login(client, "campus", user.email).json()["access_token"]
    client.post("/auth/campus/logout", headers=bearer(token))

    audit_text = " ".join(db.execute(text("SELECT CAST(a AS text) FROM core.audit_log a")).scalars())
    for secret in (PASSWORD, "Wrong-Secret-Value-123", token):
        assert secret not in audit_text
        assert secret not in caplog.text
