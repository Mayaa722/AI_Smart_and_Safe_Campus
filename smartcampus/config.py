"""Paths, API keys and settings. Everything configurable lives in settings/*.json."""
from __future__ import annotations

import copy
import json
import os
import threading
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


# EDUCATION_WRITER in .env chooses who writes the tutor answers, summaries, explanations and quizzes (Maya, 2027-01-02).
# gemini: what ran before, Prompt A for everything. luna: gpt-6-luna with Prompt A, and Prompt B with choice ids for
# quizzes (from the final-education-module-pipeline branch). Gemini keeps the picture descriptions and query preparation.
WRITERS = {
    "gemini": {"models": {"generator": "gemini-3.5-flash-lite"}, "prompt_version": "A", "quiz_prompt_version": "A",
               "quiz_choice_ids": False, "code_checks": "standard", "verify": {"ai_checks": True}},
    # luna: only the Python checks, with Abdullah's stricter ones; no AI fact checker and no AI quiz solvers (Maya)
    "luna": {"models": {"generator": "gpt-6-luna"}, "prompt_version": "A", "quiz_prompt_version": "B",
             "quiz_choice_ids": True, "code_checks": "strict", "verify": {"ai_checks": False}},
}
WRITER_KEYS = {"luna": "OPENAI_API_KEY"}


class WriterNotReady(RuntimeError):
    """The chosen writer cannot run. Never replaced by the other writer without a word."""


_chosen: str | None = None  # set by a professor in AI settings; back to .env when the backend starts again
_this_request = threading.local()  # the Free / Paid switch of one page: only for the request it started


def env_writer() -> str:
    """The writer chosen in .env (or the environment). Empty means gemini."""
    name = (api_key("EDUCATION_WRITER") or "gemini").strip().lower()
    if name not in WRITERS:
        raise WriterNotReady(f"EDUCATION_WRITER={name} is not known. Use gemini or luna.")
    return name


def writer() -> str:
    """The writer in use: the page's Free / Paid switch for this request, else AI settings, else .env."""
    return getattr(_this_request, "name", None) or _chosen or env_writer()


def writer_ready(name: str) -> None:
    """A writer without its key is refused, never replaced."""
    if name not in WRITERS:
        raise WriterNotReady(f"{name} is not known. Use gemini or luna.")
    key = WRITER_KEYS.get(name)
    if key and not api_key(key):
        raise WriterNotReady(f"{name} needs {key} in .env, and it is empty.")


class for_this_request:
    """with for_this_request("luna"): ... makes one job's AI calls use that writer; others keep theirs."""
    def __init__(self, name: str | None):
        self.name = name

    def __enter__(self):
        self.before = getattr(_this_request, "name", None)
        _this_request.name = self.name

    def __exit__(self, *exc):
        _this_request.name = self.before


def choose_writer(name: str) -> str:
    """AI settings: changes the writer at once, for work that starts after this. Only in memory (no table), so
    .env wins again after a restart. A writer without its key is refused, never replaced."""
    global _chosen
    writer_ready(name)
    _chosen = name
    return name


def check_writer() -> str:
    """Called at start: stops with a clear message when the chosen writer has no key."""
    name = writer()
    key = WRITER_KEYS.get(name)
    if key and not api_key(key):
        raise WriterNotReady(f"EDUCATION_WRITER={name} needs {key} in .env. It is empty, so nothing starts. "
                             "Put the key in .env, or set EDUCATION_WRITER=gemini.")
    return name


def strict_checks(settings: dict) -> bool:
    """Abdullah's stricter Python checks (luna)."""
    return settings.get("code_checks") == "strict"


def ai_checks(settings: dict) -> bool:
    """False with luna: no AI fact checker and no AI quiz solvers, only the Python checks."""
    return bool(settings.get("verify", {}).get("ai_checks", True))


def load_settings(overrides: dict | None = None, path: Path | None = None) -> dict:
    settings = json.loads((path or CONFIG_DIR / "settings.json").read_text(encoding="utf-8"))
    name = writer()
    settings = _deep_merge(settings, {**WRITERS[name], "writer": name})
    return _deep_merge(settings, overrides or {})


# Settings in .env for the two paid keys (Maya, 2027-01-02). The defaults are what ran before: the free Nemotron with
# OpenRouter's 50 requests a day. Each daily limit is counted by our own ledger, so a mistake cannot spend a lot.
NEMOTRON = "openrouter-nemotron-super"
NEMOTRON_MODEL_ENV, NEMOTRON_LIMIT_ENV, OPENAI_LIMIT_ENV = "NEMOTRON_MODEL", "NEMOTRON_DAILY_LIMIT", "OPENAI_DAILY_LIMIT"


class SettingError(ValueError):
    """A setting in .env that cannot be used. Nothing runs with a guessed value."""


def _daily_limit(name: str) -> int | None:
    value = api_key(name)
    if not value:
        return None
    if not value.isdigit() or int(value) < 1:
        raise SettingError(f"{name} must be a whole number of calls a day, 1 or more.")
    return int(value)


def load_models(path: Path | None = None) -> dict:
    models = json.loads((path or CONFIG_DIR / "models.json").read_text(encoding="utf-8"))
    models = {name: spec for name, spec in models.items() if not name.startswith("_")}
    if NEMOTRON in models:
        models[NEMOTRON]["model"] = api_key(NEMOTRON_MODEL_ENV) or models[NEMOTRON]["model"]
        models[NEMOTRON]["rpd"] = _daily_limit(NEMOTRON_LIMIT_ENV) or models[NEMOTRON]["rpd"]
    openai_limit = _daily_limit(OPENAI_LIMIT_ENV)
    for spec in models.values():
        if openai_limit and spec.get("key_env") == "OPENAI_API_KEY":
            spec["rpd"] = openai_limit
    return models
