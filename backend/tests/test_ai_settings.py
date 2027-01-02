"""AI settings (Maya, 2 January 2027): a professor chooses free gemini or paid luna. Fake AI and fake key checks
only: no call leaves this computer, and no key is ever sent to the browser."""
import pytest

from app.education import ai
from smartcampus import config, keycheck
from smartcampus.config import load_settings
from tests.test_education import PROF, campus, fake_ai, search  # noqa: F401 (fixtures)

SETTINGS = f"{PROF}/ai-settings"
KEYS = {"GEMINI_API_KEY": "AIza-test-SECRET-gemini", "GROQ_API_KEY": "gsk-test-SECRET-groq",
        "OPENAI_API_KEY": "sk-test-SECRET-openai", "OPENROUTER_API_KEY": "sk-or-test-SECRET-router"}


@pytest.fixture
def keys(monkeypatch):
    """Fake keys, fake key states, and the writer of .env (gemini) at the start of each test."""
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("EDUCATION_WRITER", "gemini")
    monkeypatch.setattr(config, "_chosen", None)
    monkeypatch.setattr(ai, "last_paid_failure", None)
    states = {"gemini": "ready", "groq": "ready", "openai": "ready", "openrouter": "not_set"}
    monkeypatch.setattr(keycheck, "status", lambda provider: states[provider])

    def no_network(*args, **kwargs):
        raise AssertionError("no call may leave this computer in the tests")
    monkeypatch.setattr(keycheck.requests, "get", no_network)


def put(caller, writer, code=200):
    return caller._check(caller.client.put(SETTINGS, json={"writer": writer}, headers=caller.headers), code)


def test_a_student_can_neither_open_nor_change_ai_settings(campus, keys):
    campus.student.get(SETTINGS, code=403)
    put(campus.student, "luna", 403)
    assert config.writer() == "gemini"


def test_a_professor_sees_the_writer_key_states_and_paid_calls_but_never_a_key(campus, keys):
    response = campus.professor.client.get(SETTINGS, headers=campus.professor.headers)
    view = response.json()
    assert view["writer"] == view["default"] == "gemini"
    assert view["keys"] == {"gemini": "ready", "groq": "ready", "openai": "ready", "openrouter": "not_set"}
    assert set(view["paid_today"]) == {"used", "limit"}
    for value in KEYS.values():  # not the key, and not a piece of it
        assert value not in response.text and value[-10:] not in response.text
    assert "SECRET" not in response.text


def test_pressing_paid_changes_the_writer_at_once_with_prompt_b_and_only_the_python_checks(campus, keys):
    view = put(campus.professor, "luna")
    assert view["writer"] == "luna" and view["default"] == "gemini"
    s = load_settings()
    assert (s["writer"], s["models"]["generator"], s["quiz_prompt_version"]) == ("luna", "gpt-6-luna", "B")
    assert config.ai_checks(s) is False and config.strict_checks(s) is True
    assert put(campus.professor, "gemini")["writer"] == "gemini"
    assert load_settings()["writer"] == "gemini"


def test_paid_without_its_key_is_refused_and_the_free_one_stays(campus, keys, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    answer = put(campus.professor, "luna", 409)
    assert "OPENAI_API_KEY" in answer["detail"] and config.writer() == "gemini"


def test_an_unknown_writer_is_refused(campus, keys):
    put(campus.professor, "gpt-9", 422)


def test_a_failure_with_paid_is_shown_and_using_free_clears_it(campus, keys):
    put(campus.professor, "luna")
    ai.note_failure("The AI could not give a usable answer. Please try again.")
    shown = campus.professor.get(SETTINGS)["paid_failure"]
    assert shown["message"].startswith("The AI could not") and config.writer() == "luna"  # never changed alone
    assert put(campus.professor, "gemini")["paid_failure"] is None


def test_a_failure_with_free_is_not_called_a_paid_failure(campus, keys):
    ai.note_failure("The AI could not give a usable answer. Please try again.")
    assert campus.professor.get(SETTINGS)["paid_failure"] is None


def test_the_backend_starting_again_goes_back_to_env(keys, monkeypatch):
    monkeypatch.setattr(config, "_chosen", "luna")
    assert config.writer() == "luna"
    monkeypatch.setattr(config, "_chosen", None)  # a new process starts with nothing chosen
    assert config.writer() == config.env_writer() == "gemini"


class Answer:
    def __init__(self, code):
        self.status_code = code


@pytest.mark.parametrize("provider, code, state", [
    ("openai", 200, "ready"), ("openai", 403, "ready"),  # 403 to the list of models, but it writes answers
    ("openai", 401, "refused"), ("openrouter", 403, "refused"), ("gemini", 200, "ready")])
def test_key_states(monkeypatch, provider, code, state):
    monkeypatch.setenv(keycheck.PROVIDERS[provider][0], "test-only-not-a-key")
    monkeypatch.setattr(keycheck.requests, "get", lambda *a, **k: Answer(code))
    assert keycheck.status(provider) == state


def test_an_empty_key_is_not_set_and_makes_no_call(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")

    def no_network(*args, **kwargs):
        raise AssertionError("an empty key makes no call")
    monkeypatch.setattr(keycheck.requests, "get", no_network)
    assert keycheck.status("openai") == "not_set"
