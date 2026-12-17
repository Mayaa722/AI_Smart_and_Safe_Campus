"""All settings, read from the .env file in the project root."""
import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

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

    # Demo users (seed script only)
    demo_password_student: str = ""
    demo_password_professor: str = ""
    demo_password_therapist: str = ""
    demo_password_security: str = ""
    demo_password_clinic: str = ""

    @property
    def database_name(self) -> str:
        # The tests set USE_TEST_DB=1 so they never touch the demo data.
        return self.postgres_test_db if os.getenv("USE_TEST_DB") == "1" else self.postgres_db

    @property
    def database_url(self) -> str:
        return (f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
                f"@{self.db_host}:{self.db_port}/{self.database_name}")


settings = Settings()
