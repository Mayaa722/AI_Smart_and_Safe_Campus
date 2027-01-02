"""All settings, read from the .env file in the project root."""
import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_HELP_NUMBER = "123456"
ROOT = Path(__file__).resolve().parents[2]  # project root (where .env lives)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Database
    postgres_db: str
    postgres_test_db: str
    postgres_user: str
    postgres_password: str
    db_host: str = "127.0.0.1"
    db_port: int = 5432

    # Sessions (NFR-SEC-04)
    session_idle_minutes: int = 30
    session_max_hours: int = 12

    # Failed login limit
    login_max_failures: int = 5
    login_window_minutes: int = 15

    # ---- Safety module ----
    # Key the Safety AI service sends with each detection. Empty = detections refused.
    safety_service_key: str = ""
    # Below the model's own threshold a detection is ignored (studentA preset fa_5).
    model_min_confidence_fire: float = 0.21
    model_min_confidence_smoke: float = 0.29
    # Violence (MobileNetV4-MEAA, calibrated score). Below the floor: ignored. From the floor up to the alert score:
    # borderline, it also goes to Security, clearly marked. From the alert score: violence, when two windows
    # in a row show it. From the fast alert score: violence at once.
    violence_normal_floor: float = Field(default=0.53, ge=0, le=1)
    violence_alert_threshold: float = Field(default=0.69, ge=0, le=1)
    violence_fast_alert: float = Field(default=0.85, ge=0, le=1)
    # With 0 or 1 person in the window the score must be at least this. Lower ones are only logged.
    violence_0person_override: float = Field(default=0.85, ge=0, le=1)
    violence_1person_override: float = Field(default=0.75, ge=0, le=1)
    # From this many people a video is shown as crowded. A crowd is never an incident.
    crowd_threshold: int = 6
    # Smoke below this is LOW severity and only logged.
    low_confidence_threshold: float = 0.40
    severity_fire: str = "HIGH"
    severity_smoke: str = "MEDIUM"
    severity_violence: str = "HIGH"
    severity_violence_borderline: str = "MEDIUM"
    incident_cooldown_seconds: int = 60  # a camera is quiet this long after an incident is closed
    dismissed_cooldown_seconds: int = 600  # and this long after Security dismissed one
    review_timeout_seconds: int = 60
    alert_retry_seconds: int = 10
    alert_max_attempts: int = 3
    ws_auth_timeout_seconds: float = 5
    ws_session_recheck_seconds: float = 60
    background_jobs: bool = True
    background_interval_seconds: float = 5
    # Evidence images: outside the project and outside OneDrive, never committed.
    evidence_dir: Path = Path.home() / ".smart_campus" / "evidence"
    evidence_max_bytes: int = 2_000_000
    # Uploaded videos (step 2B): outside the project and outside OneDrive, never committed.
    safety_service_url: str = "http://127.0.0.1:8100"
    upload_dir: Path = Path.home() / ".smart_campus" / "uploads"
    upload_max_mb: int = 500
    upload_formats: str = "mp4,avi,mov,mkv"
    upload_max_minutes: float = 10
    upload_retention_days: int = 30
    # Live browser camera (step 2C)
    live_max_fps: float = Field(default=8, gt=0)  # the violence model needs 7.5
    live_max_frame_kb: int = 500
    live_service_timeout_seconds: float = 10
    # Recorded moments of live dangers, saved in the clips folder inside upload_dir. 0 and 0 = no recordings.
    clip_seconds_before: float = Field(default=10, ge=0, le=60)
    clip_seconds_after: float = Field(default=10, ge=0, le=60)
    clip_retention_days: int = 30
    dev_test_page: bool = False  # /dev/live-camera, never on in production

    # ---- Education module ----
    # Uploaded lectures, processed slides, the AI answer cache and the AI call log: outside the project.
    education_dir: Path = Path.home() / ".smart_campus" / "education"
    lecture_max_mb: int = Field(default=50, gt=0, le=50)
    search_service_url: str = "http://127.0.0.1:8200"
    search_service_key: str = ""
    ai_daily_call_limit: int = Field(default=200, ge=0)  # our own stop, retries included; 0 = no limit
    # Extra AI checks. Always on for content a professor publishes. About 3 more calls per quiz question.
    practice_ai_checks: bool = False
    tutor_ai_checks: bool = False
    # Dalil (update spec D4). Both stay off until Maya has checked them by hand (2027-01-02): the five level books,
    # and the lit line in the open book.
    dalil_levels: bool = False
    dalil_lit_line: bool = False
    weak_concept_below: float = Field(default=0.6, ge=0, le=1)  # share of correct practice answers

    # ---- Well-being module ----
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_model: str = "@cf/openai/gpt-oss-20b"           # writes Bloom's replies
    cloudflare_risk_model: str = "@cf/google/gemma-4-26b-a4b-it"  # checks every message
    chat_timeout_seconds: float = Field(default=60, gt=0)
    risk_check_timeout_seconds: float = Field(default=30, gt=0)  # one try of at most two, a student is waiting
    # Our own stop for Bloom's replies in 24 hours (0 = no limit). The risk check is counted but never stopped.
    chat_daily_call_limit: int = Field(default=500, ge=0)
    wellbeing_dir: Path = Path.home() / ".smart_campus" / "wellbeing"  # the AI call log only
    wellbeing_encryption_key: str = ""
    # The help number is a placeholder until the team has a confirmed one. With the placeholder the chat
    # runs only in DEMO_MODE, and the number is always labelled "DEMO NUMBER, NOT REAL".
    help_number: str = PLACEHOLDER_HELP_NUMBER
    demo_mode: bool = False
    # Who is told about a crisis: therapists only, and only with the student's consent (may change).
    crisis_alert_requires_consent: bool = True
    # The same concern again within this time, while the alert is still unread, makes no second alert.
    crisis_alert_repeat_minutes: int = Field(default=10, ge=0)

    # Demo users (seed script only)
    demo_password_student: str = ""
    demo_password_professor: str = ""
    demo_password_therapist: str = ""
    demo_password_security: str = ""
    demo_password_clinic: str = ""

    @property
    def upload_extensions(self) -> set[str]:
        return {"." + f.strip().lower().lstrip(".") for f in self.upload_formats.split(",") if f.strip()}

    @property
    def database_name(self) -> str:
        # The tests set USE_TEST_DB=1 so they never touch the demo data.
        return self.postgres_test_db if os.getenv("USE_TEST_DB") == "1" else self.postgres_db

    @property
    def database_url(self) -> str:
        return (f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
                f"@{self.db_host}:{self.db_port}/{self.database_name}")


settings = Settings()
