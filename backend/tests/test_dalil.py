"""Update spec D4: Dalil, the Tutor. The name and the level in the prompt, the level kept only while its setting is
on, the open book's page and lit line, "not found" from covered_by_lecture, the first visit, who may see what, and
that Dalil and Joud never read each other's data."""
import ast
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.models import Role
from app.education import dalil
from app.education.models import DalilSeen, TutorSession
from smartcampus.features import explain
from tests.conftest import bearer
from tests.test_education import PROF, STUD, campus, fake_ai, published, ready, search  # noqa: F401

APP = Path(__file__).resolve().parents[1] / "app"


def _ask(c, text="What does TCP guarantee?", level=None):
    body = {"mode": "DIRECT", **({"level": level} if level else {})}
    session = c.student.post(f"{STUD}/lectures/{c.lecture_id}/tutor", body, 201)
    result = c.student.done(c.student.post(f"{STUD}/tutor/{session['session_id']}/messages", {"text": text}, 202))
    return session, result


@pytest.fixture
def systems(fake_ai, monkeypatch):
    seen = []
    respond = fake_ai.respond

    def keep(system, user, schema, images):
        if fake_ai.kind(schema) == "explain":
            seen.append((system, user))
        return respond(system, user, schema, images)
    monkeypatch.setattr(fake_ai, "respond", keep)
    return seen


# ---------- the prompt: only the name and the level ----------

def test_a_students_tutor_is_called_dalil_and_only_the_name_changes(published, systems):
    _ask(published)
    system, _ = systems[-1]
    original = explain.prompts.get("system")
    assert system.startswith("You are Dalil, the tutor,") and "SmartCampus Tutor" not in system
    assert system.replace("You are Dalil, the tutor,", "You are SmartCampus Tutor,", 1) == original


def test_the_level_is_ignored_while_its_setting_is_off(published, systems, db):
    assert settings.dalil_levels is False  # off until Maya has checked it
    session, _ = _ask(published, level=2)
    assert session["level"] is None and db.get(TutorSession, uuid.UUID(session["session_id"])).level is None
    assert "<student_level>" not in systems[-1][1]


def test_with_the_setting_on_the_level_is_kept_and_sent(published, systems, monkeypatch):
    monkeypatch.setattr(settings, "dalil_levels", True)
    session, _ = _ask(published, level=1)
    assert session["level"] == 1
    _, user = systems[-1]
    assert "<student_level>" in user and "1 of 5" in user and explain.LEVELS[1] in user
    assert "never changes the facts" in user
    published.student.post(f"{STUD}/lectures/{published.lecture_id}/tutor", {"level": 6}, 422)


def test_the_professors_tutor_is_not_dalil_and_has_no_level(published, systems, monkeypatch):
    monkeypatch.setattr(settings, "dalil_levels", True)
    session = published.professor.post(f"{PROF}/lectures/{published.lecture_id}/tutor", code=201)
    published.professor.done(published.professor.post(f"{PROF}/tutor/{session['session_id']}/messages",
                                                      {"text": "What does TCP guarantee?"}, 202))
    system, user = systems[-1]
    assert "SmartCampus Tutor" in system and "Dalil" not in system and "<student_level>" not in user


def test_deleting_a_chat_deletes_its_level(published, db, monkeypatch):
    monkeypatch.setattr(settings, "dalil_levels", True)
    session, _ = _ask(published, level=4)
    published.student.delete(f"{STUD}/tutor/{session['session_id']}")
    assert db.get(TutorSession, uuid.UUID(session["session_id"])) is None


# ---------- the open book ----------

PAGE = {"page": 12, "title": "When accuracy misleads", "text": (
    "In many problems the important class is small.\n"
    "• When one class is rare, accuracy can look high and still miss it.\n"
    "This is why we also report recall.")}


def words_alike(texts, candidates):
    """Stands in for the search service's meaning model: shared words (cosine of the word sets)."""
    from tests.education_fakes import FakeSearch
    return FakeSearch().request("POST", "/similarity", {"texts": texts, "candidates": candidates}).json()["scores"]


def test_the_lit_line_is_a_sentence_of_the_lecture_itself():
    answer = "A model can look accurate and still miss the rare class: when one class is rare, accuracy can look high."
    page, line = dalil.lit_line(answer, [PAGE], words_alike)
    assert line == "When one class is rare, accuracy can look high and still miss it."
    assert line in PAGE["text"]


def test_no_lit_line_when_no_sentence_is_close_enough():
    page, line = dalil.lit_line("Precision counts the false alarms.", [PAGE], words_alike)
    assert page["page"] == 12 and line is None  # "From this page"
    assert dalil.lit_line("anything", [], words_alike) is None


def test_no_lit_line_when_the_meaning_cannot_be_measured():
    answer = "When one class is rare, accuracy can look high and still miss it."
    assert dalil.lit_line(answer, [PAGE], lambda texts, candidates: None) == (PAGE, None)


BATCHES = {"page": 2, "title": "", "text": (
    "CSCI 461 - Deep Learning - Lecture 4 notes (sample test document) Page 2 of 2\n3. Optimizers and Batches\n•\n"
    "Batch size is the number of samples used for one update. One epoch is one full pass over the training set; "
    "with 60,000 images and a batch size of 64, one epoch has 938 iterations (60,000 / 64 rounded up).")}


def test_a_heading_is_never_part_of_the_lit_sentence():
    assert "Batch size is the number of samples used for one update." in dalil.sentences(BATCHES["text"])
    assert not any("Optimizers and Batches" in s for s in dalil.sentences(BATCHES["text"]))


def test_the_sentence_with_the_answers_number_comes_first():
    answer = "One epoch has 938 iterations [slide 2]. Batch size is the number of samples used for one update [slide 2]."
    everything_close = lambda texts, candidates: [[0.9] * len(candidates) for _ in texts]  # noqa: E731
    _, line = dalil.lit_line(answer, [BATCHES], everything_close)
    assert "938 iterations" in line


def test_a_far_weaker_sentence_does_not_win_only_by_its_number():
    answer = "Batch size is the number of samples used for one update, for example 64 [slide 2]."
    def scores(texts, candidates):
        return [[0.95 if c.startswith("Batch size is") else 0.75 for c in candidates] for _ in texts]
    _, line = dalil.lit_line(answer, [BATCHES], scores)
    assert line == "Batch size is the number of samples used for one update."


def test_the_follow_up_question_and_additional_teaching_are_not_compared():
    said = dalil.answer_sentences("TCP keeps the order of segments [slide 2].\n\nAdditional teaching: QUIC also does "
                                  "this.\n\nWould you like an example?\n\nهل نكمل مع بعض؟")
    assert said == ["TCP keeps the order of segments ."]


def test_the_meaning_is_asked_only_while_the_lit_line_is_on(published, search, monkeypatch):
    session, result = _ask(published)
    path = f"{STUD}/tutor/{session['session_id']}/answers/{result['message']['message_id']}/page"
    published.student.get(path)
    assert not any("candidates" in body for body in search.sent)


def test_arabic_is_searched_in_the_lectures_language_and_answered_in_egyptian(published, fake_ai):
    from smartcampus.features.explain import ARABIC_BLOCK
    before = fake_ai.count("query")
    _ask(published, "يعني إيه TCP وبيضمن إيه؟")
    assert fake_ai.count("query") == before + 1  # the query step writes an English search query
    asked = [user for kind, user in fake_ai.calls if kind == "explain"][-1]
    assert ARABIC_BLOCK in asked
    before = fake_ai.count("query")
    _ask(published, "What does TCP guarantee?")
    assert fake_ai.count("query") == before  # an English first question on an English lecture: as before
    asked = [user for kind, user in fake_ai.calls if kind == "explain"][-1]
    assert ARABIC_BLOCK not in asked


def test_not_in_the_lecture_gets_a_fixed_sentence_in_the_language_of_the_question(published, fake_ai, db):
    from smartcampus.features.explain import NOT_COVERED, NOT_COVERED_AR
    fake_ai.covered = "no"
    _, result = _ask(published, "Who won the football match?")
    assert result["message"]["text"] == NOT_COVERED
    _, result = _ask(published, "مين كسب الماتش إمبارح؟")
    assert result["message"]["text"] == NOT_COVERED_AR and result["message"]["slides"] == []


def test_the_page_comes_with_the_answer_and_the_lit_line_only_while_its_setting_is_on(published, fake_ai, monkeypatch):
    session, result = _ask(published)
    path = f"{STUD}/tutor/{session['session_id']}/answers/{result['message']['message_id']}/page"
    off = published.student.get(path)
    assert off["found"] is True and off["page"] == result["message"]["slides"][0] and off["lit"] is None
    monkeypatch.setattr(settings, "dalil_lit_line", True)
    fake_ai.tutor_answer = max(off["text"].split("\n"), key=len)  # an answer that says a sentence of the cited page
    session, result = _ask(published)
    on = published.student.get(f"{STUD}/tutor/{session['session_id']}/answers/{result['message']['message_id']}/page")
    assert on["lit"] and on["lit"] in on["text"]


def test_not_found_comes_from_covered_by_lecture(published, fake_ai):
    fake_ai.covered = "no"
    session, result = _ask(published, "Who won the football match?")
    assert result["covered_by_lecture"] == "no" and result["message"]["found"] is False
    page = published.student.get(f"{STUD}/tutor/{session['session_id']}/answers/{result['message']['message_id']}/page")
    assert page == {"found": False, "page": None, "title": None, "text": None, "lit": None}
    fake_ai.covered = "yes"
    _, result = _ask(published)
    assert result["message"]["found"] is True


def test_only_the_students_own_chat(published, client, signed_in):
    session, result = _ask(published)
    path = f"{STUD}/tutor/{session['session_id']}/answers/{result['message']['message_id']}/page"
    published.other_student.get(path, 404)
    published.student.get(f"{STUD}/tutor/{session['session_id']}/answers/{session['session_id']}/page", 404)
    for role in (Role.PROFESSOR, Role.THERAPIST, Role.SECURITY):
        _, token = signed_in(role)
        assert client.get(path, headers=bearer(token)).status_code == 403
        assert client.get(f"{STUD}/dalil", headers=bearer(token)).status_code == 403


# ---------- the first visit ----------

def test_the_first_visit_is_saved_with_the_account(published, db):
    first = published.student.get(f"{STUD}/dalil")
    assert first == {"seen": False, "levels": False, "lit_line": False}
    published.student.post(f"{STUD}/dalil/seen", code=204)
    published.student.post(f"{STUD}/dalil/seen", code=204)  # twice is fine
    assert published.student.get(f"{STUD}/dalil")["seen"] is True
    assert published.other_student.get(f"{STUD}/dalil")["seen"] is False
    assert db.scalar(select(DalilSeen.student_id)) == published.student.user.user_id


# ---------- Dalil never sees Well-being, and Joud never sees Tutor chats ----------

def _imports(folder: Path) -> set[str]:
    names = set()
    for file in folder.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                names |= {f"{node.module}.{a.name}" for a in node.names} | {node.module}
            elif isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
    return names


def test_dalil_never_reads_wellbeing():
    used = _imports(APP / "education") | _imports(APP.parent.parent / "smartcampus")
    assert not [name for name in used if name.startswith("app.wellbeing")]


def test_joud_never_reads_tutor_chats():
    used = _imports(APP / "wellbeing")
    assert not [name for name in used if name.endswith(("TutorSession", "TutorMessage")) or "education.student" in name]


def test_additional_teaching_in_the_middle_of_a_paragraph_is_not_compared():
    said = dalil.answer_sentences("Dropout is turned off at test time [slide 2]. Additional teaching: it also "
                                  "acts like training many smaller networks.")
    assert said == ["Dropout is turned off at test time ."]


def test_formulas_count_only_when_nothing_is_close_without_them():
    # gemini said Adam's defaults only in formulas (Arabic test, 2 January 2027)
    answer = r"The defaults of the optimizer are $\eta = 0.001$ and $\beta_1 = 0.9$ [slide 2]."
    assert dalil.answer_sentences(answer, formulas=True) == ["The defaults of the optimizer are η = 0.001 and β 1 = 0.9 ."]
    page = {"page": 2, "text": "Adam is the default optimizer for all labs. Its defaults are η = 0.001 and β1 = 0.9."}
    def scores(texts, candidates):  # only the sentence with the formulas is close to the defaults
        return [[0.9 if "η" in t and "η" in c else 0.5 for c in candidates] for t in texts]
    _, line = dalil.lit_line(answer, [page], scores)
    assert line == "Its defaults are η = 0.001 and β1 = 0.9."
    def without_formulas_close(texts, candidates):
        return [[0.8 if "η" not in t and c.startswith("Adam") else 0.99 if "η" in t else 0.5 for c in candidates]
                for t in texts]
    _, line = dalil.lit_line(answer, [page], without_formulas_close)
    assert line == "Adam is the default optimizer for all labs."
