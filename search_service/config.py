"""Settings of the search service, read from the .env file in the project root."""
from typing import Literal
from pathlib import Path
from pydantic import Field

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]  # project root (where .env and smartcampus/ live)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Same key as the backend. Empty = the service does not start.
    search_service_key: str = ""
    # bge-m3 and the reranker (about 4.5 GB) are kept here, outside the project. Never committed.
    search_models_dir: Path = Path.home() / ".smart_campus" / "models" / "search"
    # Slide chunks and their ChromaDB index.
    search_data_dir: Path = Path.home() / ".smart_campus" / "search"

    # Loads the same models in half precision: about 2.5 GB of memory instead of 5, but much slower.
    search_low_memory: bool = False
    search_assets_dir: Path | None = None
    search_embed: Literal["cpu", "cuda16", "cuda32"] = "cpu"
    search_rank: Literal["cpu", "cuda16", "cuda32"] = "cpu"
    search_documents: int = Field(3, ge=1, le=32)
    search_depth: int = Field(30, ge=1, le=100)
    search_threads: int = Field(0, ge=0, le=128)
    search_rerank_batch: int = Field(0, ge=0, le=64)
    search_result_cache_size: int = Field(0, ge=0, le=128)


settings = Settings()
