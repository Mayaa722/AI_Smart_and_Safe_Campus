"""A student's own study files and progress: they work like a lecture, and nobody else can reach them."""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.models import AuditLog
from app.database import Base, engine
from app.education import ai, own_files
from app.education.lectures import file_path
from app.education.models import (GeneratedEducationalContent, Lecture, LectureMaterial, Quiz, QuizAttempt,
                                  TutorMessage, TutorSession)
from tests.education_fakes import pdf_bytes
from tests.test_education import PROF, STUD, campus, fake_ai, published, ready, search, take, upload  # noqa: F401

OWN = f"{STUD}/own-files"


def add(caller, data=None, name="my notes.pdf", title=None, code=202):
    form = {"data": {"title": title}} if title else {}
    return caller.post(OWN, code=code, files={"file": (name, pdf_bytes() if data is None else data)}, **form)


@pytest.fixture
def own(campus):  # noqa: F811
    answer = add(campus.student)
    campus.student.done(answer)
    campus.own_id = answer["lecture"]["lecture_id"]
    return campus


def chat(caller, lecture_id):
    session_id = caller.post(f"{STUD}/lectures/{lecture_id}/tutor", {}, 201)["session_id"]
    return caller.done(caller.post(f"{STUD}/tutor/{session_id}/messages", {"text": "What does TCP guarantee?"}, 202))


def new_quiz(caller, lecture_id):
    return caller.done(caller.post(f"{STUD}/lectures/{lecture_id}/quizzes", {"questions": 3}, 202))["quiz_id"]


def test_an_own_file_is_read_and_listed(own):
    [item] = own.student.get(OWN)
    assert (item["title"], item["course_id"], item["file"]["status"]) == ("my notes", None, "READY")
    lecture = own.student.get(f"{STUD}/lectures/{own.own_id}")
    assert lecture["content"] == [] and [f["file_name"] for f in lecture["files"]] == ["my notes.pdf"]


def test_the_student_can_choose_the_title(campus):  # noqa: F811
    assert add(campus.student, title="  Chapter 4 ")["lecture"]["title"] == "Chapter 4"


def test_tutor_and_quiz_work_without_a_professor(own, db):
    assert "TCP keeps the order" in chat(own.student, own.own_id)["message"]["text"]
    _, result = take(own.student, db, new_quiz(own.student, own.own_id))
    assert result["score"] == result["max_score"] == 3


def test_the_own_summary_is_private_and_never_published(own):
    own.student.done(own.student.post(f"{OWN}/{own.own_id}/summary", code=202))
    [content] = own.student.get(f"{STUD}/lectures/{own.own_id}")["content"]
    assert content["content_type"] == "SUMMARY" and "Overview" in content["text"] and content["published_at"] is None
    own.other_student.get(f"{STUD}/lectures/{own.own_id}", 404)
    own.professor.get(f"{PROF}/content/{content['content_id']}", 404)
    own.professor.post(f"{PROF}/content/{content['content_id']}/publish", code=404)


def test_the_own_file_comes_back_unchanged(own):
    [item] = own.student.get(OWN)
    answer = own.student.client.get(f"{STUD}/files/{item['file']['material_id']}", headers=own.student.headers)
    assert answer.status_code == 200 and answer.content.startswith(b"%PDF-")


def test_nobody_else_reaches_an_own_file(own):
    material_id = own.student.get(OWN)[0]["file"]["material_id"]
    other = own.other_student
    assert other.get(OWN) == []
    for path in (f"lectures/{own.own_id}", f"files/{material_id}", f"lectures/{own.own_id}/concepts"):
        other.get(f"{STUD}/{path}", 404)
    for path in (f"lectures/{own.own_id}/tutor", f"lectures/{own.own_id}/quizzes", f"own-files/{own.own_id}/process",
                 f"own-files/{own.own_id}/summary"):
        other.post(f"{STUD}/{path}", {}, 404)
    other.delete(f"{OWN}/{own.own_id}", 404)
    for professor in (own.professor, own.other_professor):
        professor.get(f"{PROF}/lectures/{own.own_id}", 404)
        professor.post(f"{PROF}/materials/{material_id}/process", code=404)
        professor.post(f"{PROF}/lectures/{own.own_id}/content", {"content_type": "SUMMARY"}, 404)
        upload(professor, own.own_id, code=404)
    assert own.own_id not in str(own.professor.get(f"{PROF}/courses/{own.course_id}/lectures"))
    assert own.student.get(f"{STUD}/courses/{own.course_id}/lectures") == []


def test_a_course_lecture_is_not_an_own_file(published):  # noqa: F811
    for path in ("process", "summary"):
        published.student.post(f"{OWN}/{published.lecture_id}/{path}", code=404)
    published.student.delete(f"{OWN}/{published.lecture_id}", 404)


@pytest.mark.parametrize("name, data", [("a.txt", b"text"), ("a.pdf", b"not a pdf"), ("a.pdf", b"")])
def test_wrong_files_are_refused_and_leave_nothing(campus, db, name, data):  # noqa: F811
    add(campus.student, data, name, code=422)
    assert db.scalar(select(func.count()).select_from(Lecture).where(Lecture.owner_id.is_not(None))) == 0


def test_a_file_that_is_not_ready_cannot_be_studied(campus):  # noqa: F811
    answer = add(campus.student, b"%PDF-damaged")
    campus.student.failed(answer)
    lecture_id = answer["lecture"]["lecture_id"]
    for path in (f"{STUD}/lectures/{lecture_id}/quizzes", f"{OWN}/{lecture_id}/summary"):
        campus.student.post(path, {}, 409)
    session_id = campus.student.post(f"{STUD}/lectures/{lecture_id}/tutor", {}, 201)["session_id"]
    campus.student.post(f"{STUD}/tutor/{session_id}/messages", {"text": "x"}, 409)


def test_the_number_of_own_files_is_limited(own, monkeypatch):
    monkeypatch.setattr(own_files, "MAX_FILES", 1)
    assert "Delete one first" in add(own.student, code=409)["detail"]


def test_deleting_removes_everything(own, db):
    chat(own.student, own.own_id)
    take(own.student, db, new_quiz(own.student, own.own_id))
    own.student.done(own.student.post(f"{OWN}/{own.own_id}/summary", code=202))
    material = db.scalar(select(LectureMaterial))
    path, folder = file_path(material), ai.processed_folder(own_files.doc_id(material))
    assert path.is_file() and folder.is_dir()
    db.rollback()
    own.student.delete(f"{OWN}/{own.own_id}")
    for table in (LectureMaterial, Quiz, QuizAttempt, TutorSession, TutorMessage, GeneratedEducationalContent):
        assert db.scalar(select(func.count()).select_from(table)) == 0, table
    assert not path.exists() and not folder.exists()


def test_deleting_keeps_the_same_file_of_somebody_else(campus, db):  # noqa: F811
    data = pdf_bytes()
    campus.professor.done(upload(campus.professor, campus.lecture_id, data))
    answer = add(campus.student, data)
    campus.student.done(answer)
    fingerprints = {own_files.doc_id(m) for m in db.scalars(select(LectureMaterial))}
    assert len(fingerprints) == 1
    db.rollback()
    campus.student.delete(f"{OWN}/{answer['lecture']['lecture_id']}")
    assert ai.processed_folder(fingerprints.pop()).is_dir()
    assert campus.professor.get(f"{PROF}/lectures/{campus.lecture_id}")["materials"][0]["status"] == "READY"


def test_a_file_being_processed_is_not_deleted(own, db):
    db.scalar(select(LectureMaterial)).status = "PROCESSING"
    db.commit()
    own.student.delete(f"{OWN}/{own.own_id}", 409)


def test_study_activity_is_not_in_the_audit_log(own, db):
    own.student.done(own.student.post(f"{OWN}/{own.own_id}/summary", code=202))
    own.student.delete(f"{OWN}/{own.own_id}")
    actions = db.scalars(select(AuditLog.action).where(AuditLog.performed_by == own.student.user.user_id)).all()
    assert set(actions) <= {"LOGIN"}


def test_progress_of_a_new_student_is_empty(campus):  # noqa: F811
    assert campus.student.get(f"{STUD}/progress") == {
        "totals": {"quizzes": 0, "average_percent": None, "tutor_questions": 0, "own_files": 0},
        "quizzes": [], "lectures": [], "review": []}


def test_progress_counts_course_lectures_and_own_files(published, db):  # noqa: F811
    student = published.student
    answer = add(student)
    own_id = answer["lecture"]["lecture_id"]
    student.done(answer)
    take(student, db, new_quiz(student, published.lecture_id), right=False)
    take(student, db, new_quiz(student, own_id))
    chat(student, own_id)
    view = student.get(f"{STUD}/progress")
    assert view["totals"] == {"quizzes": 2, "average_percent": 50, "tutor_questions": 1, "own_files": 1}
    assert [(q["lecture"], q["percent"]) for q in view["quizzes"]] == [("Lecture 3", 0), ("my notes", 100)]
    assert {(x["title"], x["own"], x["average_percent"]) for x in view["lectures"]} == {
        ("Lecture 3", False, 0), ("my notes", True, 100)}
    assert view["review"] and all(r["lecture_id"] == published.lecture_id and r["correct"] == 0 and r["can_open"]
                                  for r in view["review"])
    assert published.other_student.get(f"{STUD}/progress")["totals"]["quizzes"] == 0
    published.professor.post(f"{PROF}/content/{published.content_id}/reject")  # taken back: the result stays
    view = student.get(f"{STUD}/progress")
    assert view["totals"]["quizzes"] == 2 and not view["review"][0]["can_open"]


def test_a_lecture_has_a_course_or_an_owner(db):
    db.add(Lecture(title="x", sequence=1))
    with pytest.raises(IntegrityError, match="ck_lecture_course_or_owner"):
        db.commit()


def test_the_migration_matches_the_models(migrated):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_schemas": True, "compare_type": True})
        assert [d for d in compare_metadata(context, Base.metadata) if "education" in str(d)] == []
