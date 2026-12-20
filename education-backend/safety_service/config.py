"""Settings of the Safety AI service, read from the .env file in the project root."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]  # project root (where .env lives)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", protected_namespaces=())

    # Same key as the backend: the service sends it, and the backend sends it to start a job.
    safety_service_key: str = ""
    backend_url: str = "http://127.0.0.1:8000"
    # Model files: outside the project, never committed (see README).
    model_dir: Path = Path.home() / ".smart_campus" / "models"
    model_name: str = ""     # empty = default_model of config.json (studentA)
    model_preset: str = ""   # empty = default_preset of config.json (fa_5)
    ov_device: str = "auto"  # auto = Intel GPU if there is one, else CPU (same as the demo)
    sample_fps: float = 5
    # Violence model (step 2D). The backend reads the same numbers from .env.
    violence_model_dir: Path = Path.home() / ".smart_campus" / "models" / "violence"
    violence_threshold: float = 0.49306
    violence_borderline_margin: float = 0.08
    violence_min_persons: int = 2
    crowd_threshold: int = 6


settings = Settings()
