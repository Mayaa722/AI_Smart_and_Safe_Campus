"""Test setup. Tests always use the separate test database, never the demo data."""
import os

import tempfile

os.environ["USE_TEST_DB"] = "1"  # must be set before the app is imported
os.environ["BACKGROUND_JOBS"] = "false"  # tests call the jobs directly
os.environ["SAFETY_SERVICE_KEY"] = "test-service-key"
os.environ["EVIDENCE_DIR"] = tempfile.mkdtemp(prefix="campus-test-evidence-")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="campus-test-uploads-")
os.environ["EDUCATION_DIR"] = tempfile.mkdtemp(prefix="campus-test-education-")
# Empty keys: even by mistake, a test can never make a real AI call.
for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "SEARCH_SERVICE_KEY",
            "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"):
    os.environ[key] = ""
os.environ["EDUCATION_WRITER"] = "gemini"  # the default; the tests of luna change it themselves
for key in ("NEMOTRON_MODEL", "NEMOTRON_DAILY_LIMIT", "OPENAI_DAILY_LIMIT"):  # the defaults
    os.environ[key] = ""
os.environ["WELLBEING_DIR"] = tempfile.mkdtemp(prefix="campus-test-wellbeing-")
os.environ["WELLBEING_ENCRYPTION_KEY"] = "dGVzdC1vbmx5LWtleS1ub3QtYS1zZWNyZXQtMTIzNDU="  # made up, tests only
os.environ["HELP_NUMBER"], os.environ["DEMO_MODE"] = "123456", "true"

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
        connection.execute(text(
            'TRUNCATE core."user", core.audit_log, core.auth_session, safety.camera, safety.video_upload, '
            'safety.incident, safety.alert, safety.alert_delivery, safety.medical_request, '
            'education.course CASCADE'))
    service.limiter.clear_all()
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    # "with" runs the app's startup, which live updates need
    with TestClient(app) as test_client:
        yield test_client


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


# ---------- safety helpers ----------

SERVICE_HEADERS = {"X-Service-Key": "test-service-key"}
# Smallest valid JPEG start; enough for the evidence checks
JPEG = b"\xff\xd8\xff\xe0" + b"evidence-frame"


def wait_until(condition, timeout: float = 3.0) -> bool:
    """Live updates are sent in the background; wait briefly for their effect."""
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


@pytest.fixture
def camera(db):
    from app.safety.models import Camera
    cam = Camera(location="Building B, floor 2")
    db.add(cam)
    db.commit()
    return cam


@pytest.fixture
def signed_in(client, make_user):
    """signed_in(Role.SECURITY) -> (user, token) signed in on the role's own website."""
    def sign_in(role: Role, **kwargs):
        user = make_user(role, **kwargs)
        token = login(client, SITE_OF[role], user.email).json()["access_token"]
        return user, token
    return sign_in


@pytest.fixture
def detect(client, camera):
    """detect("FIRE", 0.8) reports a detection from the test camera."""
    def report(event_type: str, confidence: float, image: bytes | None = None, **source):
        import base64
        if event_type == "VIOLENCE":
            source.setdefault("people_count", 2)
        body = {"source_type": "CAMERA", "camera_id": str(camera.camera_id), "event_type": event_type,
                "confidence": confidence, **source}
        if image is not None:
            body["image_base64"] = base64.b64encode(image).decode()
        response = client.post("/internal/detections", json=body, headers=SERVICE_HEADERS)
        assert response.status_code == 200, response.text
        return response.json()
    return report
