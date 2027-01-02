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
    monkeypatch.setattr(ai, "students_may_choose", False)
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


# ---------- the Free / Paid switch on the pages that use AI (fake AI only) ----------

from tests.test_education import STUD, ask, published, ready  # noqa: E402,F401 (fixtures)


def job_of(caller, answer):
    return caller.job(answer)


def test_students_do_not_see_the_switch_until_a_professor_lets_them(published, keys):
    assert published.student.get(f"{STUD}/ai-choice")["can_choose"] is False
    assert published.professor.get(f"{PROF}/ai-choice")["can_choose"] is True
    put_body(published.student, {"students_may_choose": True}, 403)
    assert put_body(published.professor, {"students_may_choose": True})["students_may_choose"] is True
    seen = published.student.client.get(f"{STUD}/ai-choice", headers=published.student.headers)
    assert seen.json()["can_choose"] is True and "keys" not in seen.json() and "SECRET" not in seen.text


def test_the_server_refuses_paid_from_a_student_while_it_is_off(published, keys):
    path = f"{STUD}/lectures/{published.lecture_id}/quizzes"
    refused = published.student.post(path, {"questions": 3, "writer": "luna"}, 403)
    assert "professor" in refused["detail"]
    assert published.student.job(published.student.post(path, {"questions": 3, "writer": "gemini"}, 202))["writer"] == "gemini"


def test_a_student_quiz_with_paid_when_allowed_is_written_by_luna_and_says_so(published, keys):
    put_body(published.professor, {"students_may_choose": True})
    path = f"{STUD}/lectures/{published.lecture_id}/quizzes"
    job = published.student.job(published.student.post(path, {"questions": 3, "writer": "luna"}, 202))
    assert job["state"] == "DONE" and job["writer"] == "luna"
    quiz = published.student.get(f"{STUD}/quizzes/{job['result']['quiz_id']}")
    assert quiz["writer"] == "luna"
    assert config.writer() == "gemini"  # only that page's request: AI settings did not change


def test_dalil_with_the_switch_and_without_it(published, keys):
    _, answer = ask(published, "What is UDP?")
    session = published.student.post(f"{STUD}/lectures/{published.lecture_id}/tutor", {"mode": "DIRECT"}, 201)["session_id"]
    published.student.post(f"{STUD}/tutor/{session}/messages", {"text": "What is UDP?", "writer": "luna"}, 403)
    history = published.student.get(f"{STUD}/tutor/{session}")
    assert all(m["writer"] in (None, "gemini") for m in history["messages"])


def test_a_professor_draft_with_paid_keeps_ai_settings_on_free(ready, keys):
    answer = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/content",
                                  {"content_type": "SUMMARY", "writer": "luna"}, 202)
    job = ready.professor.job(answer)
    assert job["writer"] == "luna" and job["state"] == "DONE"
    assert ready.professor.get(f"{PROF}/content/{job['result']['content_id']}")["writer"] == "luna"
    assert ready.professor.get(SETTINGS)["writer"] == "gemini"


def test_paid_on_a_page_without_its_key_is_refused_and_not_replaced(ready, keys, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    answer = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/content",
                                  {"content_type": "SUMMARY", "writer": "luna"}, 409)
    assert "OPENAI_API_KEY" in answer["detail"]


def test_a_paid_daily_limit_says_so_and_is_shown_in_ai_settings(ready, keys, monkeypatch):
    def over(*args, **kwargs):
        raise ai.QuotaExceeded("daily limit of 50")
    monkeypatch.setattr(lectures_module(), "write_content", over)
    answer = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/content",
                                  {"content_type": "SUMMARY", "writer": "luna"}, 202)
    assert ready.professor.failed(answer) == ai.PAID_LIMIT_REACHED
    assert ready.professor.get(SETTINGS)["paid_failure"]["message"] == ai.PAID_LIMIT_REACHED
    assert config.writer() == "gemini"


def test_letting_students_choose_is_off_again_after_a_restart(keys, monkeypatch):
    assert ai.students_may_choose is False


def lectures_module():
    from app.education import lectures
    return lectures


def put_body(caller, body, code=200):
    return caller._check(caller.client.put(SETTINGS, json=body, headers=caller.headers), code)
