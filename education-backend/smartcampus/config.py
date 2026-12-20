"""Paths, API keys and settings. Everything configurable lives in settings/*.json."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
CONFIG_DIR = PACKAGE / "settings"
PROMPTS_DIR = PACKAGE / "prompt_files"
# Processed lectures, answer cache and call log: outside the project, never committed.
RUNS_DIR = Path(os.environ.get("SMARTCAMPUS_RUNS") or Path.home() / ".smart_campus" / "education" / "runs")


def api_key(name: str, path: Path = PACKAGE.parent / ".env") -> str:
    """One API key, read when it is needed. A real environment variable (also an empty one) wins over .env,
    so tests can switch real calls off."""
    if name in os.environ:
        return os.environ[name].strip()
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.strip().partition("=")
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return ""


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_settings(overrides: dict | None = None, path: Path | None = None) -> dict:
    settings = json.loads((path or CONFIG_DIR / "settings.json").read_text(encoding="utf-8"))
    return _deep_merge(settings, overrides or {})


def load_models(path: Path | None = None) -> dict:
    models = json.loads((path or CONFIG_DIR / "models.json").read_text(encoding="utf-8"))
    return {name: spec for name, spec in models.items() if not name.startswith("_")}
