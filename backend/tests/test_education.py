"""Education module with a fake AI and a fake search service (education_fakes.py)."""
import io
import json
import logging
import uuid

import docx
import pptx
import pytest
from sqlalchemy import func, select

from app.config import Settings, settings
from app.core.models import AuditLog, Role
from app.education import ai, jobs, lectures, sharing
from app.education.models import (AnswerKey, Course, CourseAssignment, Enrollment, GeneratedEducationalContent,
                                  LectureConcept, LectureMaterial, Quiz, QuizAttempt, QuizQuestion, TutorMessage)
from smartcampus import calls
from smartcampus.config import api_key, load_models, load_settings
from smartcampus.llm import LLMClient, QuotaExceeded
from tests.conftest import bearer, wait_until
from tests.education_fakes import SECRET_EXPLANATION, SECRET_RATIONALE, SLIDES, FakeAI, FakeSearch, pdf_bytes

PROF, STUD = "/education/professor", "/education/student"


@pytest.fixture
def fake_ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(ai, "make_llms", fake.llms)
    return fake


@pytest.fixture
def search(monkeypatch):
    fake = FakeSearch()
    monkeypatch.setattr(ai, "search_request", fake.request)
    return fake


class Caller:
    def __init__(self, client, user, token):
        self.client, self.user, self.headers = client, user, bearer(token)

    def get(self, path, code=200):
        return self._check(self.client.get(path, headers=self.headers), code)

    def post(self, path, body=None, code=None, **kwargs):
        return self._check(self.client.post(path, json=body, headers=self.headers, **kwargs), code)

    def delete(self, path, code=204):
        return self._check(self.client.delete(path, headers=self.headers), code)

    @staticmethod
    def _check(response, code):
        if code:
            assert response.status_code == code, response.text
        else:
            assert response.status_code < 300, response.text
        return response.json() if response.content else None

    def job(self, answer):
        """Waits for an AI request and returns its final state."""
        path = f"/education/jobs/{(answer.get('job') or answer)['job_id']}"
        assert wait_until(lambda: self.get(path)["state"] in ("DONE", "FAILED"), 30)
        return self.get(path)

    def done(self, answer):
        state = self.job(answer)
        assert state["state"] == "DONE", state
        return state["result"]

    def failed(self, answer):
        state = self.job(answer)
        assert state["state"] == "FAILED", state
        return state["error"]


@pytest.fixture
def campus(client, db, signed_in, fake_ai, search):
    """One course with its professor and student, plus a professor and a student who are not in it."""
    class Campus:
        pass
    c = Campus()
    c.professor, c.other_professor = (Caller(client, *signed_in(Role.PROFESSOR)) for _ in range(2))
    c.student, c.other_student = (Caller(client, *signed_in(Role.STUDENT)) for _ in range(2))
    course = Course(course_id=uuid.uuid4(), code="NET1", title="Networks")
    db.add(course)
    db.flush()
    db.add(CourseAssignment(course_id=course.course_id, professor_id=c.professor.user.user_id))
    db.add(Enrollment(course_id=course.course_id, student_id=c.student.user.user_id))
    db.commit()
    c.course_id = str(course.course_id)
    c.lecture_id = c.professor.post(f"{PROF}/courses/{c.course_id}/lectures", {"title": "Lecture 3"}, 201)["lecture_id"]
    return c


def upload(caller, lecture_id, data=None, name="networks.pdf", code=202):
    return caller.post(f"{PROF}/lectures/{lecture_id}/materials", code=code,
                       files={"file": (name, pdf_bytes() if data is None else data)})


def make_content(caller, lecture_id, content_type="SUMMARY", topic=None):
    return caller.post(f"{PROF}/lectures/{lecture_id}/content", {"content_type": content_type, "topic": topic}, 202)


def publish(caller, content_id):
    caller.post(f"{PROF}/content/{content_id}/approve")
    return caller.post(f"{PROF}/content/{content_id}/publish")


@pytest.fixture
def ready(campus):
    campus.material_id = campus.professor.done(upload(campus.professor, campus.lecture_id))["material_id"]
    return campus


@pytest.fixture
def published(ready):
    ready.content_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    publish(ready.professor, ready.content_id)
    return ready


@pytest.fixture
def quiz(published):
    made = published.student.done(published.student.post(f"{STUD}/lectures/{published.lecture_id}/quizzes", {"questions": 3}))
    published.quiz_id = made["quiz_id"]
    return published


def take(caller, db, quiz_id, right=True):
    """Answers the whole quiz, all right or all wrong, and returns (attempt id, result)."""
    attempt_id = caller.post(f"{STUD}/quizzes/{quiz_id}/attempts", code=201)["attempt_id"]
    answers = []
    for q in caller.get(f"{STUD}/quizzes/{quiz_id}")["questions"]:
        correct = str(db.get(AnswerKey, uuid.UUID(q["question_id"])).correct_option_id)
        options = [o["option_id"] for o in q["options"]]
        answers.append({"question_id": q["question_id"],
                        "option_id": correct if right else next(o for o in options if o != correct)})
    return attempt_id, caller.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})


# ---------- models, keys and limits ----------

def test_only_the_agreed_models_and_providers():
    models = {name: (m["model"], m["key_env"]) for name, m in load_models().items()}
    assert models == {
        "gemini-3.5-flash-lite": ("gemini-3.5-flash-lite", "GEMINI_API_KEY"),
        "groq-gpt-oss-120b": ("openai/gpt-oss-120b", "GROQ_API_KEY"),
        "openrouter-nemotron-super": ("nvidia/nemotron-3.5-super-vl:free", "OPENROUTER_API_KEY")}
    assert set(load_settings()["models"].values()) == set(models)


def test_tests_can_never_make_a_real_call():
    assert [api_key(k) for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY")] == ["", "", ""]


def test_our_own_call_limit_counts_every_request_and_never_logs_the_key(monkeypatch, tmp_path):
    from smartcampus import llm
    monkeypatch.setattr(calls, "LOG", tmp_path / "calls.jsonl")
    monkeypatch.setattr(calls, "_limit", 2)
    monkeypatch.setenv("TEST_API_KEY", "very-secret-key")
    sent = []

    def fake_post(url, headers, json, timeout):
        sent.append(url)
        raise llm._Fatal("no internet in tests")

    monkeypatch.setattr(llm.requests, "post", fake_post)
    client = LLMClient("t", {"provider": "openai_compat", "model": "m", "key_env": "TEST_API_KEY", "base_url": "http://x"},
                       cache=False, runs_dir=tmp_path)
    for _ in range(2):
        assert not client.generate("s", "a private question", task="explain").ok
    with pytest.raises(QuotaExceeded, match="limit of 2"):
        client.generate("s", "a private question", task="explain")
    log = (tmp_path / "calls.jsonl").read_text()
    assert len(sent) == 2 and len(log.splitlines()) == 2
    assert "very-secret-key" not in log and "private" not in log
    assert json.loads(log.splitlines()[0])["provider"] == "test"


# ---------- lectures and files ----------

def test_upload_process_and_concepts(ready, db, fake_ai, search):
    lecture = ready.professor.get(f"{PROF}/lectures/{ready.lecture_id}")
    [material] = lecture["materials"]
    assert material["status"] == "READY" and material["file_name"] == "networks.pdf"
    assert {c["name"]: c["slides"] for c in lecture["concepts"]} == {
        "Transport protocols": [2], "IP addressing": [3], "Multipath": [4]}
    assert fake_ai.count("concepts") == 1
    assert all("image" not in page for page in search.sent[0]["pages"])  # only text leaves for the search service


def test_processing_again_repeats_no_ai_call(ready, fake_ai):
    before = len(fake_ai.calls)
    ready.professor.done(ready.professor.post(f"{PROF}/materials/{ready.material_id}/process"))
    assert len(fake_ai.calls) == before


def test_pptx_and_docx_are_read_as_text(campus, search):
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text, slide.placeholders[1].text = "Routing", "Routers forward packets. " * 20
    document = docx.Document()
    document.add_heading("Switching")
    document.add_paragraph("Switches forward frames. " * 20)
    for name, source in (("a.pptx", deck), ("b.docx", document)):
        buffer = io.BytesIO()
        source.save(buffer)
        result = campus.professor.done(upload(campus.professor, campus.lecture_id, buffer.getvalue(), name))
        assert any("text only" in w for w in result["warnings"])
    assert "Routers forward" in json.dumps(search.sent) and "Switches forward" in json.dumps(search.sent)


@pytest.mark.parametrize("name, data, code", [
    ("virus.exe", b"MZ", 422), ("fake.pdf", b"hello", 422), ("empty.pdf", b"", 422), ("noextension", b"%PDF-", 422)])
def test_wrong_files_are_refused(campus, db, name, data, code):
    upload(campus.professor, campus.lecture_id, data, name, code)
    assert db.scalar(select(func.count()).select_from(LectureMaterial)) == 0
    assert not list((lectures.Path(settings.education_dir) / "files").glob("*.part"))


def test_too_large_file_is_refused(campus, monkeypatch):
    monkeypatch.setattr(settings, "lecture_max_mb", 1)
    upload(campus.professor, campus.lecture_id, b"%PDF-" + b"0" * 1024 * 1024, code=413)


def test_a_file_name_cannot_leave_the_folder(campus, db):
    upload(campus.professor, campus.lecture_id, name="..\\..\\evil.pdf")
    material = db.scalar(select(LectureMaterial))
    assert material.file_name == "evil.pdf"
    assert lectures.file_path(material).resolve().parent == (lectures.Path(settings.education_dir) / "files").resolve()


def test_damaged_file_fails_with_a_clear_reason(campus):
    error = campus.professor.failed(upload(campus.professor, campus.lecture_id, b"%PDF-1.7 broken"))
    [material] = campus.professor.get(f"{PROF}/lectures/{campus.lecture_id}")["materials"]
    assert material["status"] == "FAILED" and material["failure_reason"] == error != ""
    assert "Something went wrong" not in error


def test_search_service_down_then_retry(campus, search):
    search.down = True
    answer = upload(campus.professor, campus.lecture_id)
    assert "search service is not available" in campus.professor.failed(answer)
    search.down = False
    path = f"{PROF}/materials/{answer['material']['material_id']}/process"
    campus.professor.done(campus.professor.post(path))


def test_daily_limit_during_concepts_keeps_the_lecture_usable(campus, fake_ai):
    fake_ai.fail["concepts"] = QuotaExceeded("Provider daily quota reached: 429 raw")
    result = campus.professor.done(upload(campus.professor, campus.lecture_id))
    assert any("daily AI limit" in w for w in result["warnings"]) and "429" not in str(result)
    fake_ai.fail.clear()
    campus.professor.done(campus.professor.post(f"{PROF}/materials/{result['material_id']}/process"))
    assert len(campus.professor.get(f"{PROF}/lectures/{campus.lecture_id}")["concepts"]) == 3


def test_interrupted_processing_can_be_repeated_after_a_restart(ready, db):
    db.get(LectureMaterial, uuid.UUID(ready.material_id)).status = "PROCESSING"
    db.commit()
    lectures.reset_interrupted(db)
    [material] = ready.professor.get(f"{PROF}/lectures/{ready.lecture_id}")["materials"]
    assert material["status"] == "FAILED" and "restarted" in material["failure_reason"]


# ---------- AI content and review ----------

def test_summary_is_checked_saved_reviewed_and_published(ready, db, fake_ai):
    content_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    content = ready.professor.get(f"{PROF}/content/{content_id}")
    assert content["status"] == "VALIDATED" and content["version"] == 1 and fake_ai.count("check") == 1
    assert "[slide " in content["text"] and ":p" not in content["text"]
    ready.professor.post(f"{PROF}/content/{content_id}/publish", code=409)  # not approved yet
    assert publish(ready.professor, content_id)["status"] == "PUBLISHED"
    row = db.get(GeneratedEducationalContent, uuid.UUID(content_id))
    assert row.reviewed_by == ready.professor.user.user_id and row.published_at
    actions = db.scalars(select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(content_id))).all()
    assert set(actions) == {"CONTENT_GENERATED", "CONTENT_APPROVED", "CONTENT_PUBLISHED"}


def test_explanation_of_a_topic(ready, fake_ai):
    content_id = ready.professor.done(
        make_content(ready.professor, ready.lecture_id, "EXPLANATION", "TCP ordered delivery"))["content_id"]
    content = ready.professor.get(f"{PROF}/content/{content_id}")
    assert content["content_type"] == "EXPLANATION" and content["title"] == "TCP ordered delivery"
    assert content["slides"] and fake_ai.count("check") == 1
    assert "TCP ordered delivery" in next(user for kind, user in fake_ai.calls if kind == "explain")


def test_a_topic_outside_the_slides_is_refused(ready, db):
    error = ready.professor.failed(make_content(ready.professor, ready.lecture_id, "EXPLANATION", "volcano eruption"))
    assert "do not cover" in error
    assert db.scalar(select(func.count()).select_from(GeneratedEducationalContent)) == 0


@pytest.mark.parametrize("problem, message", [
    ("wrong", "did not pass the fact check"), ("checker down", "could not be checked"),
    ("limit", "daily AI limit"), ("writer down", "could not give a usable answer")])
def test_content_that_is_not_verified_is_never_saved(ready, db, fake_ai, problem, message):
    if problem == "wrong":
        fake_ai.claim_label = "contradicted"
    elif problem == "checker down":
        fake_ai.fail["check"] = "HTTP 500 secret detail"
    elif problem == "limit":
        fake_ai.fail["check"] = QuotaExceeded("Provider daily quota reached: secret detail")
    else:
        fake_ai.fail["summary"] = "HTTP 500 secret detail"
    error = ready.professor.failed(make_content(ready.professor, ready.lecture_id))
    assert message in error and "secret detail" not in error
    assert db.scalar(select(func.count()).select_from(GeneratedEducationalContent)) == 0


def test_topic_rules(ready):
    path = f"{PROF}/lectures/{ready.lecture_id}/content"
    ready.professor.post(path, {"content_type": "EXPLANATION"}, 422)
    ready.professor.post(path, {"content_type": "EXPLANATION", "topic": "   "}, 422)
    ready.professor.post(path, {"content_type": "SUMMARY", "topic": "x"}, 422)


def test_content_needs_a_ready_file(campus):
    campus.professor.post(f"{PROF}/lectures/{campus.lecture_id}/content", {"content_type": "SUMMARY"}, 409)


# ---------- what students see ----------

def test_students_see_only_published_content(ready):
    student, lecture = ready.student, f"{STUD}/lectures/{ready.lecture_id}"
    content_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    ready.professor.post(f"{PROF}/content/{content_id}/approve")  # approved is not published
    assert student.get(f"{STUD}/courses/{ready.course_id}/lectures") == []
    student.get(lecture, 404)
    student.post(f"{lecture}/tutor", {}, 404)
    student.post(f"{lecture}/quizzes", {}, 404)
    ready.professor.post(f"{PROF}/content/{content_id}/publish")
    hidden = ready.professor.done(make_content(ready.professor, ready.lecture_id, "EXPLANATION", "TCP delivery"))
    body = student.get(lecture)
    assert [c["content_id"] for c in body["content"]] == [content_id] and hidden["content_id"] not in str(body)
    assert not {"status", "warnings", "version", "material_id"} & set(body["content"][0])


def test_rejecting_takes_published_content_back(published):
    published.professor.post(f"{PROF}/content/{published.content_id}/reject")
    published.student.get(f"{STUD}/lectures/{published.lecture_id}", 404)
    published.professor.post(f"{PROF}/content/{published.content_id}/publish", code=409)


def test_only_the_newest_published_summary_is_shown(published):
    newer = published.professor.done(make_content(published.professor, published.lecture_id))["content_id"]
    publish(published.professor, newer)
    content = published.student.get(f"{STUD}/lectures/{published.lecture_id}")["content"]
    assert [c["content_id"] for c in content] == [newer]


def test_a_dropped_student_loses_access(published, db):
    session_id = published.student.post(f"{STUD}/lectures/{published.lecture_id}/tutor", {})["session_id"]
    db.scalar(select(Enrollment)).status = "DROPPED"
    db.commit()
    assert published.student.get(f"{STUD}/courses") == []
    published.student.get(f"{STUD}/lectures/{published.lecture_id}", 404)
    published.student.post(f"{STUD}/tutor/{session_id}/messages", {"text": "TCP?"}, 404)


def test_the_tutor_never_uses_a_newer_unpublished_file(published, fake_ai):
    slides = [*SLIDES[:1], ("Exam", "The secret exam question is about TCP ordered delivery. " * 5)]
    published.professor.done(upload(published.professor, published.lecture_id, pdf_bytes(slides), "exam.pdf"))
    ask(published, "What about TCP ordered delivery?")
    assert "secret exam" not in next(user for kind, user in fake_ai.calls if kind == "explain")


def open_file(caller, file_id, code=200):
    response = caller.client.get(f"{STUD}/files/{file_id}", headers=caller.headers)
    assert response.status_code == code, response.text
    return response


def test_the_student_opens_the_original_file(campus):
    data = pdf_bytes()
    campus.professor.done(upload(campus.professor, campus.lecture_id, data, "محاضرة 3.pdf"))
    publish(campus.professor, campus.professor.done(make_content(campus.professor, campus.lecture_id))["content_id"])
    body = campus.student.get(f"{STUD}/lectures/{campus.lecture_id}")
    [file] = body["files"]
    assert set(file) == {"file_id", "file_name", "media_type"}  # not where it is stored
    assert file["file_name"] == "محاضرة 3.pdf" and body["content"][0]["file_id"] == file["file_id"]
    response = open_file(campus.student, file["file_id"])
    import pymupdf
    with pymupdf.open(stream=response.content, filetype="pdf") as received, pymupdf.open(stream=data, filetype="pdf") as source:
        assert [p.get_text() for p in received] == [p.get_text() for p in source]
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert "no-store" in response.headers["cache-control"] and response.headers["x-content-type-options"] == "nosniff"


def test_a_powerpoint_is_downloaded(campus):
    deck = pptx.Presentation()
    for title, text in SLIDES:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text, slide.placeholders[1].text = title, text
    data = io.BytesIO()
    deck.save(data)
    campus.professor.done(upload(campus.professor, campus.lecture_id, data.getvalue(), "networks.pptx"))
    publish(campus.professor, campus.professor.done(make_content(campus.professor, campus.lecture_id))["content_id"])
    [file] = campus.student.get(f"{STUD}/lectures/{campus.lecture_id}")["files"]
    response = open_file(campus.student, file["file_id"])
    assert len(pptx.Presentation(io.BytesIO(response.content)).slides) == len(SLIDES)
    assert response.headers["content-disposition"] == "attachment; filename*=UTF-8''networks.pptx"


def test_the_file_is_closed_until_something_is_published(ready):
    content_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    open_file(ready.student, ready.material_id, 404)
    ready.professor.post(f"{PROF}/content/{content_id}/approve")
    open_file(ready.student, ready.material_id, 404)
    ready.professor.post(f"{PROF}/content/{content_id}/publish")
    open_file(ready.student, ready.material_id)
    ready.professor.post(f"{PROF}/content/{content_id}/reject")  # taken back
    open_file(ready.student, ready.material_id, 404)


def test_only_enrolled_students_open_the_file(published, db):
    open_file(published.other_student, published.material_id, 404)
    open_file(published.student, uuid.uuid4(), 404)
    open_file(published.professor, published.material_id, 403)
    assert published.student.client.get(f"{STUD}/files/{published.material_id}").status_code == 401
    db.scalar(select(Enrollment)).status = "DROPPED"
    db.commit()
    open_file(published.student, published.material_id, 404)


def test_a_newer_unpublished_file_stays_hidden(published):
    slides = [*SLIDES[:1], ("Exam", "The secret exam question is about TCP ordered delivery. " * 5)]
    exam = published.professor.done(upload(published.professor, published.lecture_id, pdf_bytes(slides), "exam.pdf"))
    open_file(published.student, exam["material_id"], 404)
    assert "exam.pdf" not in json.dumps(published.student.get(f"{STUD}/lectures/{published.lecture_id}"))


def test_the_student_copy_has_no_notes_and_the_original_is_unchanged(campus, db):
    deck = pptx.Presentation()
    for title, text in SLIDES:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text, slide.placeholders[1].text = title, text
        slide.notes_slide.notes_text_frame.text = "PRIVATE-NOTE"
    data = io.BytesIO()
    deck.save(data)
    made = campus.professor.done(upload(campus.professor, campus.lecture_id, data.getvalue(), "networks.pptx"))
    publish(campus.professor, campus.professor.done(make_content(campus.professor, campus.lecture_id))["content_id"])
    response = open_file(campus.student, made["material_id"])
    copy = pptx.Presentation(io.BytesIO(response.content))
    assert len(copy.slides) == len(SLIDES) and not any(s.has_notes_slide for s in copy.slides)
    stored = lectures.file_path(db.get(LectureMaterial, uuid.UUID(made["material_id"])))
    assert stored.read_bytes() == data.getvalue()


def test_the_ai_and_the_search_never_get_notes_or_hidden_slides(campus, fake_ai, search):
    deck = pptx.Presentation()
    for title, text in [SLIDES[0], ("HIDDEN-SLIDE", "The hidden exam answer is about TCP. " * 5), *SLIDES[1:]]:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text, slide.placeholders[1].text = title, text
        slide.notes_slide.notes_text_frame.text = "PRIVATE-NOTE about TCP ordered delivery"
        if title == "HIDDEN-SLIDE":
            slide._element.set("show", "0")
    data = io.BytesIO()
    deck.save(data)
    made = campus.professor.done(upload(campus.professor, campus.lecture_id, data.getvalue(), "networks.pptx"))
    publish(campus.professor, campus.professor.done(make_content(campus.professor, campus.lecture_id))["content_id"])
    ask(campus, "What does TCP guarantee?")
    campus.student.done(campus.student.post(f"{STUD}/lectures/{campus.lecture_id}/quizzes", {"questions": 3}))
    assert {"concepts", "summary", "check", "explain", "quiz"} <= {kind for kind, _ in fake_ai.calls}
    sent = json.dumps([user for _, user in fake_ai.calls]) + json.dumps(search.sent)
    assert SLIDES[-1][1][:20] in sent  # the visible slides are there
    for private in ("PRIVATE-NOTE", "HIDDEN-SLIDE", "hidden exam answer", "speaker_notes"):
        assert private not in sent
    # slide 2 for the AI is slide 2 in the file the student opens
    pages = next(s["pages"] for s in search.sent if "pages" in s)
    copy = pptx.Presentation(io.BytesIO(open_file(campus.student, made["material_id"]).content))
    assert [p["title"] for p in pages] == [s.shapes.title.text for s in copy.slides] == [t for t, _ in SLIDES]


def test_a_deck_with_only_hidden_slides_fails_with_a_reason(campus):
    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[1])._element.set("show", "0")
    data = io.BytesIO()
    deck.save(data)
    assert "hidden" in campus.professor.failed(upload(campus.professor, campus.lecture_id, data.getvalue(), "x.pptx"))


def test_a_file_that_cannot_be_cleaned_is_not_sent(published, monkeypatch):
    def refuse(path):
        raise sharing.NotShareable("notes left")
    monkeypatch.setattr(sharing, "student_copy", refuse)
    assert "cannot be shared safely" in open_file(published.student, published.material_id, 409).json()["detail"]


def test_a_file_missing_on_disk_is_a_404(published, db):
    lectures.file_path(db.get(LectureMaterial, uuid.UUID(published.material_id))).unlink()
    open_file(published.student, published.material_id, 404)


# ---------- tutor ----------

def ask(campus, text, mode="DIRECT", session_id=None, **more):
    session_id = session_id or campus.student.post(
        f"{STUD}/lectures/{campus.lecture_id}/tutor", {"mode": mode}, 201)["session_id"]
    answer = campus.student.post(f"{STUD}/tutor/{session_id}/messages", {"text": text, **more}, 202)
    return session_id, campus.student.done(answer)


@pytest.mark.parametrize("mode", ["DIRECT", "HINT", "SOCRATIC", "PRACTICE"])
def test_tutor_modes(published, fake_ai, mode):
    session_id, result = ask(published, "What does TCP guarantee?", mode)
    assert result["message"]["slides"] and "[slide" in result["message"]["text"]
    assert mode.lower() in next(user for kind, user in fake_ai.calls if kind == "explain").lower()
    chat = published.student.get(f"{STUD}/tutor/{session_id}")
    assert [m["sender"] for m in chat["messages"]] == ["STUDENT", "TUTOR"] and chat["mode"] == mode


def test_tutor_remembers_the_chat(published, fake_ai):
    session_id, _ = ask(published, "What does TCP guarantee?")
    fake_ai.calls.clear()
    ask(published, "and why does it?", session_id=session_id)
    assert fake_ai.count("query") == 1  # the follow-up was rewritten for the search
    assert "What does TCP guarantee?" in next(user for kind, user in fake_ai.calls if kind == "explain")
    assert len(published.student.get(f"{STUD}/tutor/{session_id}")["messages"]) == 4


def test_tutor_does_not_guess_outside_the_lecture(published, fake_ai):
    _, result = ask(published, "volcano eruption history")
    assert result["covered_by_lecture"] == "no" and "won't guess" in result["message"]["text"]
    assert fake_ai.count("explain") == 0


def test_a_failed_answer_saves_nothing(published, db, fake_ai):
    fake_ai.fail["explain"] = QuotaExceeded("Provider daily quota reached: secret detail")
    session_id = published.student.post(f"{STUD}/lectures/{published.lecture_id}/tutor", {})["session_id"]
    answer = published.student.post(f"{STUD}/tutor/{session_id}/messages", {"text": "What does TCP guarantee?"})
    assert published.student.failed(answer) == ai.LIMIT_REACHED
    assert db.scalar(select(func.count()).select_from(TutorMessage)) == 0


def test_tutor_ai_check_is_off_by_default(published, fake_ai):
    fake_ai.calls.clear()
    ask(published, "What does TCP guarantee?")
    assert fake_ai.count("check") == 0


def test_the_student_can_delete_a_chat(published, db):
    session_id, _ = ask(published, "What does TCP guarantee?")
    published.student.delete(f"{STUD}/tutor/{session_id}")
    published.student.get(f"{STUD}/tutor/{session_id}", 404)
    assert db.scalar(select(func.count()).select_from(TutorMessage)) == 0


# ---------- practice quizzes ----------

def assert_no_answers(text: str):
    """No key, explanation, cited slide or concept in what the browser receives."""
    for word in (SECRET_EXPLANATION, SECRET_RATIONALE, "correct", "explanation", "answer_index", "\"slides\"",
                 "citations", "concept", "bloom", "Why the other"):
        assert word not in text, word


def test_answers_are_never_sent_before_submitting(quiz, db, client):
    student = quiz.student
    job_bodies = [json.dumps(j.view(), default=str) for j in jobs._jobs.values() if j.kind == "PRACTICE_QUIZ"]
    attempt = student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts", code=201)
    bodies = [*job_bodies, json.dumps(student.get(f"{STUD}/quizzes/{quiz.quiz_id}")), json.dumps(attempt),
              json.dumps(student.get(f"{STUD}/lectures/{quiz.lecture_id}/quizzes")),
              json.dumps(student.get(f"{STUD}/attempts/{attempt['attempt_id']}", 409)),
              json.dumps(student.post(f"{STUD}/attempts/{attempt['attempt_id']}/submit", {"answers": [
                  {"question_id": str(uuid.uuid4()), "option_id": str(uuid.uuid4())}]}, 422))]
    for body in bodies:
        assert_no_answers(body)
    assert db.scalar(select(func.count()).select_from(AnswerKey)) == 3  # the answers do exist on the server


def test_the_correct_option_is_not_always_first(quiz, db):
    positions = set()
    for key in db.scalars(select(AnswerKey)):
        question = db.get(QuizQuestion, key.question_id)
        positions.add([o.option_id for o in question.options].index(key.correct_option_id))
    assert len(positions) == 3


def test_after_submitting_the_student_sees_answers_and_explanations(quiz, db):
    attempt_id, result = take(quiz.student, db, quiz.quiz_id, right=False)
    assert (result["score"], result["max_score"]) == (0, 3)
    item = result["items"][0]
    assert item["correct"] is False and item["correct_option_id"] != item["selected_option_id"]
    assert SECRET_EXPLANATION in item["explanation"] and SECRET_RATIONALE in item["explanation"]
    assert item["slides"] and item["concept"]
    assert quiz.student.get(f"{STUD}/attempts/{attempt_id}") == result
    _, again = take(quiz.student, db, quiz.quiz_id)
    assert again["score"] == 3 and all(i["correct"] for i in again["items"])


def test_submitting_twice_or_incomplete_is_refused(quiz, db):
    attempt_id, result = take(quiz.student, db, quiz.quiz_id)
    answers = [{"question_id": i["question_id"], "option_id": i["correct_option_id"]} for i in result["items"]]
    path = f"{STUD}/attempts/{attempt_id}/submit"
    quiz.student.post(path, {"answers": answers}, 409)
    new = quiz.student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts", code=201)["attempt_id"]
    path = f"{STUD}/attempts/{new}/submit"
    quiz.student.post(path, {"answers": answers[:2]}, 422)
    quiz.student.post(path, {"answers": [*answers[:2], answers[0]]}, 422)
    mixed = [{**answers[0], "option_id": answers[1]["option_id"]}, *answers[1:]]
    assert "correct_option_id" not in str(quiz.student.post(path, {"answers": mixed}, 422))
    assert quiz.student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts")["attempt_id"] == new  # still open


def test_a_live_quiz_can_never_be_opened_here(quiz, db):
    """GRAD II: live quizzes keep the strict rule, so the practice routes must not know them at all."""
    attempt_id, _ = take(quiz.student, db, quiz.quiz_id)
    db.get(Quiz, uuid.UUID(quiz.quiz_id)).mode = "LIVE_CLASS"
    db.commit()
    quiz.student.get(f"{STUD}/quizzes/{quiz.quiz_id}", 404)
    quiz.student.get(f"{STUD}/attempts/{attempt_id}", 404)


def test_weak_concepts(quiz, db, fake_ai):
    take(quiz.student, db, quiz.quiz_id, right=False)
    [concept] = quiz.student.get(f"{STUD}/lectures/{quiz.lecture_id}/concepts")
    assert concept["weak"] is True and (concept["answered"], concept["correct"]) == (3, 0)
    take(quiz.student, db, quiz.quiz_id)
    take(quiz.student, db, quiz.quiz_id)
    [concept] = quiz.student.get(f"{STUD}/lectures/{quiz.lecture_id}/concepts")
    assert concept["weak"] is False and concept["share_correct"] == 0.67


def test_concept_falls_back_to_the_cited_slides():
    from app.education.student import pick_concept
    a, b = (LectureConcept(concept_id=uuid.uuid4(), name=n, definition="", citations=c)
            for n, c in (("a", ["0123456789ab:p1"]), ("b", ["0123456789ab:p2", "0123456789ab:p3"])))
    assert pick_concept({"concept_id": "c1", "citations": ["0123456789ab:p2"]}, [a, b]) is a
    assert pick_concept({"concept_id": "c9", "citations": ["0123456789ab:p2"]}, [a, b]) is b
    assert pick_concept({"citations": ["0123456789ab:p9"]}, [a, b]) is None
    assert pick_concept({"citations": []}, []) is None


def test_the_next_quiz_avoids_earlier_questions(quiz, db, fake_ai):
    first = db.scalar(select(QuizQuestion.prompt).limit(1))
    fake_ai.calls.clear()
    quiz.student.done(quiz.student.post(f"{STUD}/lectures/{quiz.lecture_id}/quizzes", {"questions": 3}))
    assert all("<already_asked>" in user and first in user for kind, user in fake_ai.calls if kind == "quiz")


def test_practice_ai_checks_are_off_by_default():
    assert Settings.model_fields["practice_ai_checks"].default is False


def test_quiz_on_a_topic_uses_the_search(published, search):
    published.student.done(published.student.post(
        f"{STUD}/lectures/{published.lecture_id}/quizzes", {"questions": 3, "topic": "multipath propagation"}))
    assert search.sent[-1]["queries"] == ["multipath propagation"]


def test_ask_the_tutor_about_a_question_only_after_submitting(quiz, db, fake_ai):
    student, text = quiz.student, "Why is my answer wrong?"
    question_id = student.get(f"{STUD}/quizzes/{quiz.quiz_id}")["questions"][0]["question_id"]
    attempt_id = student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts")["attempt_id"]
    session_id = student.post(f"{STUD}/lectures/{quiz.lecture_id}/tutor", {})["session_id"]
    path, ids = f"{STUD}/tutor/{session_id}/messages", {"attempt_id": attempt_id, "question_id": question_id}
    student.post(path, {"text": text, **ids}, 409)
    student.post(path, {"text": text, "question_id": question_id}, 422)
    take(student, db, quiz.quiz_id, right=False)
    student.done(student.post(path, {"text": text, **ids}))
    prompt = next(user for kind, user in reversed(fake_ai.calls) if kind == "explain")
    assert "<quiz_context>" in prompt and SECRET_EXPLANATION in prompt


# ---------- access and privacy ----------

def test_other_professors_and_students_get_404(quiz, db):
    attempt_id, _ = take(quiz.student, db, quiz.quiz_id)
    session_id, _ = ask(quiz, "What does TCP guarantee?")
    for path in (f"courses/{quiz.course_id}/lectures", f"lectures/{quiz.lecture_id}", f"content/{quiz.content_id}"):
        quiz.other_professor.get(f"{PROF}/{path}", 404)
    quiz.other_professor.post(f"{PROF}/content/{quiz.content_id}/reject", code=404)
    quiz.other_professor.post(f"{PROF}/materials/{quiz.material_id}/process", code=404)
    quiz.other_professor.post(f"{PROF}/courses/{quiz.course_id}/lectures", {"title": "x"}, 404)
    upload(quiz.other_professor, quiz.lecture_id, code=404)
    db.add(Enrollment(course_id=uuid.UUID(quiz.course_id), student_id=quiz.other_student.user.user_id))
    db.commit()  # even a classmate in the same course sees nothing private
    for path in (f"quizzes/{quiz.quiz_id}", f"attempts/{attempt_id}", f"tutor/{session_id}"):
        quiz.other_student.get(f"{STUD}/{path}", 404)
    quiz.other_student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts", code=404)
    quiz.other_student.post(f"{STUD}/tutor/{session_id}/messages", {"text": "x"}, 404)
    quiz.other_student.delete(f"{STUD}/tutor/{session_id}", 404)
    assert quiz.other_student.get(f"{STUD}/lectures/{quiz.lecture_id}/quizzes") == []
    assert quiz.other_student.get(f"{STUD}/lectures/{quiz.lecture_id}/tutor") == []
    assert quiz.other_student.get(f"{STUD}/lectures/{quiz.lecture_id}/concepts") == []


def test_a_job_belongs_to_the_user_who_started_it(ready):
    job = ready.professor.post(f"{PROF}/materials/{ready.material_id}/process")
    ready.other_professor.get(f"/education/jobs/{job['job_id']}", 404)
    ready.student.get(f"/education/jobs/{job['job_id']}", 404)
    ready.professor.done(job)


def test_every_education_route_is_closed_to_other_roles(client, signed_in):
    """Every route of the module, for every role that must not use it, and without signing in."""
    tokens = {role: signed_in(role)[1] for role in Role}
    allowed = {"professor": {Role.PROFESSOR}, "student": {Role.STUDENT}, "jobs": {Role.PROFESSOR, Role.STUDENT}}
    checked = 0
    for path, methods in client.app.openapi()["paths"].items():
        if not path.startswith("/education/"):
            continue
        real = path.replace("{action}", "approve")
        while "{" in real:
            real = real[:real.index("{")] + str(uuid.uuid4()) + real[real.index("}") + 1:]
        for method in methods:
            assert client.request(method, real).status_code == 401, path
            for role, token in tokens.items():
                if role not in allowed[path.split("/")[2]]:
                    assert client.request(method, real, headers=bearer(token)).status_code == 403, (role, path)
                    checked += 1
    assert checked > 80


def test_private_text_never_reaches_the_audit_log_or_server_logs(quiz, db, caplog, fake_ai):
    caplog.set_level(logging.DEBUG)
    secret = "my-private-question-about-TCP-delivery"
    ask(quiz, f"{secret} TCP guarantee ordered")
    fake_ai.fail["explain"] = RuntimeError(secret)
    session_id = quiz.student.post(f"{STUD}/lectures/{quiz.lecture_id}/tutor", {})["session_id"]
    quiz.student.failed(quiz.student.post(f"{STUD}/tutor/{session_id}/messages", {"text": f"{secret} TCP guarantee"}))
    take(quiz.student, db, quiz.quiz_id)
    ours = [r.getMessage() for r in caplog.records if r.name.startswith(("app", "smartcampus"))]
    assert ours and not any(secret in line for line in ours)
    rows = db.scalars(select(AuditLog)).all()
    assert not any(secret in str(row.details) for row in rows)
    assert not any(row.performed_by == quiz.student.user.user_id and row.action != "LOGIN" for row in rows)


def test_no_answer_keys_or_private_answers_are_written_to_files(quiz, db):
    ask(quiz, "What does TCP guarantee?")
    for path in lectures.Path(settings.education_dir).rglob("*.json*"):
        text = path.read_text(encoding="utf-8")
        assert SECRET_RATIONALE not in text and "TCP keeps the order of segments" not in text, path


def test_one_ai_request_at_a_time_per_user(published, monkeypatch):
    import threading
    gate = threading.Event()
    job = jobs.start(published.student.user.user_id, "TEST", lambda progress: gate.wait(20) and {})
    try:
        published.student.post(f"{STUD}/lectures/{published.lecture_id}/quizzes", {}, 409)
    finally:
        gate.set()
    published.student.done(job)


def test_the_index_is_sent_again_if_the_search_service_lost_it(published, search):
    search.lectures.clear()
    _, result = ask(published, "What does TCP guarantee?")
    assert result["covered_by_lecture"] == "yes" and search.lectures


def test_attempts_are_stored_with_the_quiz_version(quiz, db):
    take(quiz.student, db, quiz.quiz_id)
    attempt = db.scalar(select(QuizAttempt))
    assert (attempt.status, attempt.quiz_version) == ("SUBMITTED", 1)
    stored = db.get(Quiz, uuid.UUID(quiz.quiz_id))
    assert (stored.mode, stored.status, stored.frozen) == ("SELF_PRACTICE", "READY", True)


def test_new_upload_blocks_stale_publication(ready):
    prof = ready.professor
    cid = prof.done(make_content(prof, ready.lecture_id))["content_id"]
    prof.post(f"{PROF}/content/{cid}/approve")
    prof.done(upload(prof, ready.lecture_id, pdf_bytes(SLIDES), "new.pdf"))
    prof.post(f"{PROF}/content/{cid}/publish", code=409)
    assert prof.get(f"{PROF}/content/{cid}")["status"] == "APPROVED"
