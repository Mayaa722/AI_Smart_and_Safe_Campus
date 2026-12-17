"""Test setup. Tests always use the separate test database, never the demo data."""
import os

os.environ["USE_TEST_DB"] = "1"  # must be set before the app is imported

import itertools
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.core import service
from app.core.dependencies import AuthContext, require
from app.core.models import Role, Website
from app.database import SessionLocal, engine
from app.main import app

BACKEND = Path(__file__).resolve().parents[1]
PASSWORD = "Correct-Horse-Battery-9"
SITE_OF = {Role.STUDENT: "campus", Role.PROFESSOR: "campus", Role.THERAPIST: "campus",
           Role.SECURITY: "safety", Role.CLINIC: "safety"}
OTHER_SITE = {"campus": "safety", "safety": "campus"}

# Safety net: stop at once if the tests would ever point at the demo database.
assert settings.database_name == settings.postgres_test_db != settings.postgres_db, \
    "Tests must run on the test database only"


# Two small routes used only by the tests, to check role rules.
_test_routes = APIRouter(prefix="/test")


@_test_routes.get("/campus/professor-only")
def professor_only(auth: AuthContext = Depends(require(Website.CAMPUS, Role.PROFESSOR))):
    return {"ok": True}


@_test_routes.get("/safety/security-only")
def security_only(auth: AuthContext = Depends(require(Website.SAFETY, Role.SECURITY))):
    return {"ok": True}


app.include_router(_test_routes)


@pytest.fixture(scope="session")
def migrated():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def clean_database(migrated):
    """Every test starts with empty core tables and a fresh failed-login counter."""
    with engine.begin() as connection:
        connection.execute(text('TRUNCATE core."user", core.audit_log, core.auth_session CASCADE'))
    service.limiter.clear_all()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app)


_numbers = itertools.count(1)


@pytest.fixture
def make_user(db):
    def make(role: Role, email: str | None = None, active: bool = True):
        n = next(_numbers)
        user = service.create_user(db, name=f"Test {role.value} {n}",
                                   email=email or f"{role.value.lower()}{n}@campus.test",
                                   password=PASSWORD, role=role, role_number=f"T-{n}", active=active)
        db.commit()
        return user
    return make


def login(client, site: str, email: str, password: str = PASSWORD):
    return client.post(f"/auth/{site}/login", json={"email": email, "password": password})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
