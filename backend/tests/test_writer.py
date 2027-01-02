"""EDUCATION_WRITER (Maya, 2 January 2027): gemini or luna, with fake clients only. No call leaves this computer."""
import uuid

import pytest
from sqlalchemy import select

from app.education import ai
from app.education.models import AnswerKey, AnswerOption, GeneratedEducationalContent, Quiz, TutorMessage
from smartcampus import prompts
from smartcampus.config import WriterNotReady, check_writer, load_settings
from tests.education_fakes import SECRET_RATIONALE
from tests.test_education import (STUD, assert_no_answers, ask, campus, fake_ai, make_content,  # noqa: F401 (fixtures)
                                  publish, published, quiz, ready, search)

REASONS = {"The UDP protocol": SECRET_RATIONALE, "The ARP protocol": "It maps addresses",
           "The DNS protocol": "It maps names"}


@pytest.fixture
def luna(monkeypatch):
    monkeypatch.setenv("EDUCATION_WRITER", "luna")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-not-a-key")


def make_quiz(campus):
    made = campus.student.done(campus.student.post(f"{STUD}/lectures/{campus.lecture_id}/quizzes", {"questions": 3}))
    return made["quiz_id"]


def reasons_of(db, quiz_id):
    """{wrong option text: its saved reason} for every question of the quiz."""
    quiz = db.get(Quiz, uuid.UUID(quiz_id))
    found = []
    for question in quiz.questions:
        key = db.get(AnswerKey, question.question_id)
        texts = {str(o.option_id): o.text for o in db.scalars(select(AnswerOption).where(
            AnswerOption.question_id == question.question_id))}
        assert str(key.correct_option_id) not in (key.wrong_reasons or {})  # never a reason on the right answer
        found.append({texts[option]: reason for option, reason in key.wrong_reasons.items()})
    return found


def test_the_default_writer_is_gemini_with_prompt_a_for_everything(monkeypatch):
    # empty, not removed: an environment variable wins over .env, so the laptop's own .env choice is not read here
    monkeypatch.setenv("EDUCATION_WRITER", "")
    s = load_settings()
    assert (s["writer"], s["models"]["generator"], s["prompt_version"], s["quiz_prompt_version"],
            s["quiz_choice_ids"]) == ("gemini", "gemini-3.5-flash-lite", "A", "A", False)


def test_luna_writes_with_prompt_b_for_quizzes_and_gemini_keeps_pictures_and_queries(luna):
    s = load_settings()
    assert (s["writer"], s["models"]["generator"], s["prompt_version"], s["quiz_prompt_version"],
            s["quiz_choice_ids"]) == ("luna", "gpt-6-luna", "A", "B", True)
    assert s["models"]["describer"] == s["models"]["query"] == "gemini-3.5-flash-lite"
    # no AI fact checker and no AI quiz solvers with luna, only the Python checks with the stricter ones (Maya)
    assert (s["verify"]["ai_checks"], s["code_checks"]) == (False, "strict")


def test_luna_without_a_key_stops_at_the_start(monkeypatch, caplog):
    monkeypatch.setenv("EDUCATION_WRITER", "luna")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with pytest.raises(WriterNotReady, match="OPENAI_API_KEY"):
        check_writer()
    with pytest.raises(WriterNotReady) as stop:
        ai.check_ai_writer()
    assert "OPENAI_API_KEY" in str(stop.value) and "EDUCATION_WRITER=gemini" in str(stop.value)


def test_luna_with_a_key_starts_and_the_key_is_never_logged(luna, caplog):
    caplog.set_level("INFO")
    assert ai.check_ai_writer() == "luna"
    assert "test-only-not-a-key" not in caplog.text


def test_an_unknown_writer_is_refused(monkeypatch):
    monkeypatch.setenv("EDUCATION_WRITER", "claude")
    with pytest.raises(WriterNotReady, match="gemini or luna"):
        load_settings()


def test_the_app_refuses_to_start_with_luna_and_no_key(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("EDUCATION_WRITER", "luna")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with pytest.raises(BaseException) as stop:  # the server wraps it in an exception group
        with TestClient(app):
            pass
    found, todo = [], [stop.value]
    while todo:
        error = todo.pop()
        found.append(error)
        todo += list(getattr(error, "exceptions", []))
    assert any(isinstance(e, WriterNotReady) and "OPENAI_API_KEY" in str(e) for e in found)


def test_gemini_quiz_saves_writer_prompt_and_each_wrong_reason(published, db, fake_ai):
    quiz_id = make_quiz(published)
    quiz = db.get(Quiz, uuid.UUID(quiz_id))
    assert (quiz.writer, quiz.prompt) == ("gemini", "A")
    assert not any(prompts.QUIZ_CHOICE_ID_RULE in task for task in fake_ai.quiz_tasks)
    assert all(r == REASONS for r in reasons_of(db, quiz_id))


def test_luna_quiz_uses_choice_ids_and_keeps_each_reason_on_its_option(luna, published, db, fake_ai):
    quiz_id = make_quiz(published)
    quiz = db.get(Quiz, uuid.UUID(quiz_id))
    assert (quiz.writer, quiz.prompt) == ("luna", "B")
    assert fake_ai.quiz_tasks and all(prompts.QUIZ_CHOICE_ID_RULE in task for task in fake_ai.quiz_tasks)
    # the writer gave the reasons out of order (D, B, C); after the answer positions are shuffled each one is
    # still on its own option
    assert all(r == REASONS for r in reasons_of(db, quiz_id))


@pytest.mark.parametrize("writer", ["gemini", "luna"])
def test_nothing_about_the_answers_is_sent_before_finishing(writer, monkeypatch, published, db, client):
    monkeypatch.setenv("EDUCATION_WRITER", writer)
    quiz_id = make_quiz(published)
    assert_no_answers(client.get(f"{STUD}/quizzes/{quiz_id}", headers=published.student.headers).text)


@pytest.mark.parametrize("writer,prompt", [("gemini", "A"), ("luna", "A")])
def test_tutor_answers_and_summaries_save_who_wrote_them(writer, prompt, monkeypatch, ready, db, fake_ai):
    monkeypatch.setenv("EDUCATION_WRITER", writer)
    content_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    content = db.get(GeneratedEducationalContent, uuid.UUID(content_id))
    assert (content.writer, content.prompt) == (writer, prompt)
    publish(ready.professor, content_id)
    ask(ready, "What does TCP guarantee?")
    reply = db.scalar(select(TutorMessage).where(TutorMessage.sender == "TUTOR"))
    assert (reply.writer, reply.prompt) == (writer, prompt)


@pytest.mark.parametrize("writer", ["gemini", "luna"])
def test_the_results_give_the_reason_for_each_wrong_choice_only_after_finishing(writer, monkeypatch, published, db,
                                                                                  client):
    from tests.test_education import take
    monkeypatch.setenv("EDUCATION_WRITER", writer)
    quiz_id = make_quiz(published)
    attempt_id, result = take(published.student, db, quiz_id, right=False)
    for item in result["items"]:
        wrong = {o["text"]: o["why_wrong"] for o in item["options"] if o["option_id"] != item["correct_option_id"]}
        assert wrong == REASONS
        right = next(o for o in item["options"] if o["option_id"] == item["correct_option_id"])
        assert right["why_wrong"] is None and "Why the other" not in item["why_right"]


def test_old_quizzes_read_the_reasons_back_from_the_explanation(quiz, db):
    """A quiz made before the reasons had their own column still shows one reason per wrong choice."""
    from tests.test_education import take
    for key in db.scalars(select(AnswerKey)):
        key.wrong_reasons = None
    db.commit()
    _, result = take(quiz.student, db, quiz.quiz_id, right=False)
    for item in result["items"]:
        assert {o["text"]: o["why_wrong"] for o in item["options"] if o["why_wrong"]} == REASONS


def test_gemini_keeps_the_ai_checks_of_today(monkeypatch, ready, published, db, fake_ai):
    from app.education import student
    monkeypatch.setattr(student.settings, "practice_ai_checks", True)  # the checks a practice quiz can have
    s = load_settings()
    assert (s["verify"]["ai_checks"], s["code_checks"]) == (True, "standard")
    ready.professor.done(make_content(ready.professor, ready.lecture_id))
    assert fake_ai.count("check") > 0  # the fact checker ran
    before = fake_ai.count("other")
    # the fake has no answer for a blind solver, so the quiz job stops there: it shows the solver was asked
    published.student.job(published.student.post(f"{STUD}/lectures/{published.lecture_id}/quizzes", {"questions": 3}))
    assert fake_ai.count("other") > before


def test_luna_makes_no_ai_check_calls_and_still_saves(luna, monkeypatch, ready, published, db, fake_ai):
    from app.education import student
    monkeypatch.setattr(student.settings, "practice_ai_checks", True)  # even then, no AI solver with luna
    content_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    assert db.get(GeneratedEducationalContent, uuid.UUID(content_id)).writer == "luna"  # saved without a fact check
    quiz_id = make_quiz(published)
    assert len(db.get(Quiz, uuid.UUID(quiz_id)).questions) == 3
    publish(ready.professor, content_id)
    ask(ready, "What does TCP guarantee?")
    assert fake_ai.count("check") == 0 and fake_ai.count("other") == 0  # no fact checker, solver or reviewer


def test_the_nemotron_model_and_the_daily_limits_are_settings(monkeypatch):
    from smartcampus.config import load_models
    models = load_models()
    assert (models["openrouter-nemotron-super"]["model"], models["openrouter-nemotron-super"]["rpd"]) == (
        "nvidia/nemotron-3.5-super-vl:free", 50)  # the defaults: the free one, 50 a day
    assert models["gpt-6-luna"]["rpd"] == 500
    monkeypatch.setenv("NEMOTRON_MODEL", "nvidia/nemotron-3.5-super-vl")
    monkeypatch.setenv("NEMOTRON_DAILY_LIMIT", "120")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT", "80")
    models = load_models()
    assert (models["openrouter-nemotron-super"]["model"], models["openrouter-nemotron-super"]["rpd"]) == (
        "nvidia/nemotron-3.5-super-vl", 120)
    assert models["gpt-6-luna"]["rpd"] == 80


@pytest.mark.parametrize("value", ["0", "-5", "many", "1.5"])
def test_a_wrong_daily_limit_stops_instead_of_guessing(value, monkeypatch):
    from smartcampus.config import SettingError, load_models
    monkeypatch.setenv("OPENAI_DAILY_LIMIT", value)
    with pytest.raises(SettingError, match="OPENAI_DAILY_LIMIT"):
        load_models()


def test_the_daily_limit_of_a_paid_key_stops_the_calls(monkeypatch, tmp_path):
    from smartcampus import llm
    from smartcampus.config import load_models
    monkeypatch.setenv("OPENAI_DAILY_LIMIT", "2")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-not-a-key")
    sent = []
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: sent.append(1) or (_ for _ in ()).throw(
        llm._Fatal("no internet in tests")))
    client = llm.LLMClient("gpt-6-luna", load_models()["gpt-6-luna"], cache=False, runs_dir=tmp_path)
    for _ in range(2):
        client.generate("s", "q", task="explain")
    with pytest.raises(llm.QuotaExceeded, match=r"\(2\)"):
        client.generate("s", "q", task="explain")
    assert len(sent) == 2
