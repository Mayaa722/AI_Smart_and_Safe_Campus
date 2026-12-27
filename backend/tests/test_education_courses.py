"""Course management: courses, lectures, student lists, exams, assignments, grades and announcements."""
import io
import json
from datetime import timedelta

import openpyxl
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select

from app.core import service
from app.core.models import AuditLog, Role, Student
from app.core.service import now
from app.database import Base, engine
from app.education.lectures import file_path
from app.education.models import Grade, SubmissionFile
from tests.conftest import PASSWORD
from tests.education_fakes import pdf_bytes
from tests.test_education import PROF, STUD, Caller, campus, fake_ai, published, ready, search  # noqa: F401


def call(caller, method, path, body=None, code=200):
    return Caller._check(caller.client.request(method, path, json=body, headers=caller.headers), code)


def sheet(rows, name="list.csv"):
    if name.endswith(".csv"):
        return name, "\n".join(",".join(map(str, r)) for r in rows).encode("utf-8-sig")
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    data = io.BytesIO()
    book.save(data)
    return name, data.getvalue()


def send(caller, path, file, code=200):
    return caller.post(path, code=code, files={"file": file})


def hand(caller, path, *files, code=200):
    """Hands in one or more files as a student."""
    return caller.post(path, code=code, files=[("files", f) for f in files])


def new_item(campus, **values):  # noqa: F811
    body = {"kind": "EXAM", "title": "Midterm", "max_score": 20, **values}
    return campus.professor.post(f"{PROF}/courses/{campus.course_id}/items", body, 201)["item_id"]


def book(campus):  # noqa: F811
    return campus.professor.get(f"{PROF}/courses/{campus.course_id}/gradebook")


def number_of(db, caller):
    return db.get(Student, caller.user.user_id).student_id


def page(campus, caller=None, code=200):  # noqa: F811
    return (caller or campus.student).get(f"{STUD}/courses/{campus.course_id}", code)


HEAD = ["Student ID", "Name", "Email"]


# ---------- courses and lectures ----------

def test_a_professor_creates_and_renames_a_course(campus):  # noqa: F811
    course = campus.professor.post(f"{PROF}/courses", {"code": " AI200 ", "title": "Machine Learning"}, 201)
    assert course["code"] == "AI200" and course in campus.professor.get(f"{PROF}/courses")
    assert campus.other_professor.get(f"{PROF}/courses") == []
    path = f"{PROF}/courses/{course['course_id']}"
    assert call(campus.professor, "PUT", path, {"code": "AI201", "title": "ML"})["title"] == "ML"
    call(campus.other_professor, "PUT", path, {"code": "X", "title": "X"}, 404)
    call(campus.professor, "PUT", path, {"code": "NET1", "title": "ML"}, 409)
    campus.professor.post(f"{PROF}/courses", {"code": "NET1", "title": "Again"}, 409)


def test_a_lecture_moves_to_another_own_course(published):  # noqa: F811
    c = published
    target = c.professor.post(f"{PROF}/courses", {"code": "AI200", "title": "ML"}, 201)["course_id"]
    foreign = c.other_professor.post(f"{PROF}/courses", {"code": "B1", "title": "B"}, 201)["course_id"]
    path = f"{PROF}/lectures/{c.lecture_id}"
    call(c.professor, "PATCH", path, {"course_id": foreign}, 404)
    call(c.other_professor, "PATCH", path, {"title": "x"}, 404)
    moved = call(c.professor, "PATCH", path, {"course_id": target, "title": "Intro"})
    assert (moved["course_id"], moved["title"], moved["sequence"]) == (target, "Intro", 1)
    c.student.get(f"{STUD}/lectures/{c.lecture_id}", 404)  # the student is not in that course


def test_a_deleted_lecture_is_hidden_and_can_be_restored(published):  # noqa: F811
    c = published
    c.other_professor.post(f"{PROF}/lectures/{c.lecture_id}/hide", code=404)
    assert c.professor.post(f"{PROF}/lectures/{c.lecture_id}/hide")["hidden"] is True
    assert c.student.get(f"{STUD}/courses/{c.course_id}/lectures") == []
    c.student.get(f"{STUD}/lectures/{c.lecture_id}", 404)
    c.student.post(f"{STUD}/lectures/{c.lecture_id}/quizzes", {"questions": 3}, 404)
    assert c.professor.get(f"{PROF}/courses/{c.course_id}/lectures")[0]["hidden"] is True
    assert c.professor.post(f"{PROF}/lectures/{c.lecture_id}/restore")["hidden"] is False
    assert len(c.student.get(f"{STUD}/lectures/{c.lecture_id}")["content"]) == 1


# ---------- student lists ----------

@pytest.mark.parametrize("name", ["list.csv", "list.xlsx"])
def test_a_list_adds_students_and_explains_bad_rows(campus, name):  # noqa: F811
    rows = [HEAD, [221001, "Omar Ali", "Omar@uni.test"], [221002, "", "x@uni.test"], [221003, "Sara", "no-email"],
            [221001, "Twin", "twin@uni.test"], [221004, "Copy", "omar@uni.test"], ["", "", ""],
            [221005, "Mona Adel", "mona@uni.test"]]
    path = f"{PROF}/courses/{campus.course_id}/participants/import"
    result = send(campus.professor, path, sheet(rows, name))
    assert (result["added"], [e["line"] for e in result["errors"]]) == (2, [3, 4, 5, 6])
    people = {p["student_number"]: p for p in book(campus)["participants"]}
    assert people["221001"]["email"] == "omar@uni.test" and people["221001"]["pending"] and len(people) == 3
    again = send(campus.professor, path, sheet([HEAD, [221001, "Omar Aly", "omar@uni.test"]], name))
    assert (again["added"], again["updated"]) == (0, 1)
    send(campus.other_professor, path, sheet(rows, name), 404)


def test_moodle_column_names_and_semicolons_are_understood(campus):  # noqa: F811
    data = "First name;Last name;ID number;Email address\nAhmed;Samir;9;a@uni.test\n".encode("utf-16")
    send(campus.professor, f"{PROF}/courses/{campus.course_id}/participants/import", ("moodle.csv", data))
    assert "Ahmed Samir" in [p["name"] for p in book(campus)["participants"]]


@pytest.mark.parametrize("file, code", [
    (("list.pdf", b"%PDF-"), 422), (("list.xlsx", b"not excel"), 422), (("list.csv", b""), 422),
    (("list.csv", b"Name,Email\nA,a@b.co\n"), 422), (("list.csv", b"x" * (2 * 1024 * 1024 + 1)), 413)])
def test_unusable_lists_are_refused(campus, file, code):  # noqa: F811
    send(campus.professor, f"{PROF}/courses/{campus.course_id}/participants/import", file, code)


def test_a_waiting_student_is_connected_when_the_account_exists(campus, db, client):  # noqa: F811
    path = f"{PROF}/courses/{campus.course_id}/participants"
    campus.professor.post(path, {"student_number": "77-a", "name": "New One", "email": "new@uni.test"})
    campus.professor.post(path, {"student_number": "88", "name": "Wrong Mail", "email": "typo@uni.test"})
    for number, email in (("77-A", "new@uni.test"), ("88", "right@uni.test")):
        service.create_user(db, name=number, email=email, password=PASSWORD, role=Role.STUDENT, role_number=number)
    db.commit()

    def courses(email):
        token = client.post("/auth/campus/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
        return Caller(client, None, token).get(f"{STUD}/courses")
    assert [c["code"] for c in courses("new@uni.test")] == ["NET1"]
    assert courses("right@uni.test") == []  # the same number is not enough
    assert {p["name"]: p["pending"] for p in book(campus)["participants"]}.items() >= {
        "New One": False, "Wrong Mail": True}.items()


def test_a_removed_student_loses_access_and_comes_back_with_grades(campus, db):  # noqa: F811
    item = new_item(campus)
    [p] = book(campus)["participants"]
    call(campus.professor, "PUT", f"{PROF}/items/{item}/grades", {"grades": [{"participant_id": p["participant_id"], "score": 15}]}, 204)
    campus.other_professor.delete(f"{PROF}/participants/{p['participant_id']}", 404)
    campus.professor.delete(f"{PROF}/participants/{p['participant_id']}")
    assert book(campus)["participants"] == [] and campus.student.get(f"{STUD}/courses") == []
    page(campus, code=404)
    campus.professor.post(f"{PROF}/courses/{campus.course_id}/participants",
                          {"student_number": p["student_number"], "name": p["name"], "email": p["email"]})
    [back] = book(campus)["participants"]
    assert back["grades"][item]["score"] == 15 and len(campus.student.get(f"{STUD}/courses")) == 1


def test_a_wrong_student_number_can_be_corrected(campus):  # noqa: F811
    path = f"{PROF}/courses/{campus.course_id}/participants"
    campus.professor.post(path, {"student_number": "1", "name": "A", "email": "a@uni.test"})
    wrong = next(p for p in book(campus)["participants"] if p["student_number"] == "1")
    campus.professor.delete(f"{PROF}/participants/{wrong['participant_id']}")
    assert campus.professor.post(path, {"student_number": "2", "name": "A", "email": "a@uni.test"})["added"] == 1


# ---------- grades ----------

def test_grades_are_hidden_until_published_and_private(campus, db):  # noqa: F811
    item = new_item(campus)
    path = f"{PROF}/courses/{campus.course_id}/participants"
    campus.professor.post(path, {"student_number": number_of(db, campus.other_student), "name": "Other",
                                 "email": campus.other_student.user.email})
    campus.professor.post(f"{PROF}/items/{item}/publish", code=409)  # nothing to publish
    ids = {p["email"]: p["participant_id"] for p in book(campus)["participants"]}
    call(campus.professor, "PUT", f"{PROF}/items/{item}/grades", {"grades": [
        {"participant_id": ids[campus.student.user.email], "score": 17.5, "feedback": "Well done"},
        {"participant_id": ids[campus.other_student.user.email], "score": 3}]}, 204)
    assert page(campus)["items"][0]["grade"] is None and page(campus)["items"][0]["published_at"] is None
    campus.professor.post(f"{PROF}/items/{item}/publish")
    mine = page(campus)
    assert mine["items"][0]["grade"] == {"score": 17.5, "feedback": "Well done"}
    assert page(campus, campus.other_student)["items"][0]["grade"]["score"] == 3
    # a student never gets a list of classmates
    assert campus.other_student.user.email not in json.dumps(mine) and "Other" not in json.dumps(mine)
    campus.professor.post(f"{PROF}/items/{item}/unpublish")
    assert page(campus)["items"][0]["grade"] is None


def test_grades_from_a_file(campus, db):  # noqa: F811
    item, number = new_item(campus), number_of(db, campus.student)
    people = f"{PROF}/courses/{campus.course_id}/participants"
    campus.professor.post(people, {"student_number": "5", "name": "Five", "email": "five@uni.test"})
    path = f"{PROF}/items/{item}/grades/import"
    rows = [["ID number", "Email address", "Exam: Midterm (Real)", "Feedback"], [number, "", 18, "Good"],
            ["5", "five@uni.test", 21, ""], ["404", "", 10, ""], ["5", "other@uni.test", 9, ""], ["5", "", "abc", ""]]
    result = send(campus.professor, path, sheet(rows, "g.xlsx"))
    assert (result["saved"], [e["line"] for e in result["errors"]]) == (1, [3, 4, 5, 6])
    result = send(campus.professor, path, sheet([["Email", "Grade"], ["five@uni.test", "-"], [campus.student.user.email, 19]]))
    assert (result["saved"], result["empty"]) == (1, 1)
    grades = {p["student_number"]: p["grades"] for p in book(campus)["participants"]}
    assert grades[number][item] == {"score": 19, "feedback": "Good"} and grades["5"] == {}
    send(campus.professor, path, sheet([["Student ID", "Points total"], [number, 3]]), 422)
    send(campus.other_professor, path, sheet(rows, "g.xlsx"), 404)


@pytest.mark.parametrize("score", [-1, 20.5, "NaN"])
def test_impossible_grades_are_refused_together(campus, db, score):  # noqa: F811
    item = new_item(campus)
    [p] = book(campus)["participants"]
    response = campus.professor.client.put(f"{PROF}/items/{item}/grades", headers=campus.professor.headers,
                                           json={"grades": [{"participant_id": p["participant_id"], "score": score}]})
    assert response.status_code == 422 and db.scalar(select(Grade)) is None


def test_items_can_change_and_deleting_grades_needs_a_second_yes(campus):  # noqa: F811
    item = new_item(campus)
    [p] = book(campus)["participants"]
    call(campus.professor, "PUT", f"{PROF}/items/{item}/grades", {"grades": [{"participant_id": p["participant_id"], "score": 15}]}, 204)
    call(campus.professor, "PATCH", f"{PROF}/items/{item}", {"max_score": 10}, 409)
    assert call(campus.professor, "PATCH", f"{PROF}/items/{item}", {"title": "Final"})["title"] == "Final"
    call(campus.other_professor, "PATCH", f"{PROF}/items/{item}", {"title": "x"}, 404)
    campus.professor.delete(f"{PROF}/items/{item}", 409)
    campus.professor.delete(f"{PROF}/items/{item}?with_grades=true")
    assert book(campus)["items"] == []


# ---------- assignments ----------

def test_handing_in_work(campus, db):  # noqa: F811
    due = (now() + timedelta(days=2)).isoformat()
    task = new_item(campus, kind="ASSIGNMENT", title="Report", due_at=due, instructions="Two pages")
    path = f"{STUD}/items/{task}/submission"
    first = hand(campus.student, path, ("a.pdf", pdf_bytes()))
    old = file_path(db.scalar(select(SubmissionFile)))
    db.rollback()
    second = hand(campus.student, path, ("b.pdf", pdf_bytes()), ("notes.zip", b"PK\x03\x04rest"))
    assert first["submission_id"] == second["submission_id"] and not second["late"] and not old.exists()
    assert [f["file_name"] for f in second["files"]] == ["b.pdf", "notes.zip"]
    hand(campus.student, path, ("c.exe", b"MZ"), code=422)
    hand(campus.other_student, path, ("a.pdf", pdf_bytes()), code=404)
    [p] = book(campus)["participants"]
    assert [f["file_name"] for f in p["submissions"][task]["files"]] == ["b.pdf", "notes.zip"]
    file = second["files"][0]["file_id"]
    answer = campus.professor.client.get(f"{PROF}/submission-files/{file}", headers=campus.professor.headers)
    assert answer.content.startswith(b"%PDF-")
    campus.other_professor.get(f"{PROF}/submission-files/{file}", 404)
    campus.other_student.get(f"{STUD}/submission-files/{file}", 404)
    call(campus.professor, "PUT", f"{PROF}/items/{task}/grades", {"grades": [{"participant_id": p["participant_id"], "score": 15}]}, 204)
    campus.professor.post(f"{PROF}/items/{task}/publish")
    hand(campus.student, path, ("late.pdf", pdf_bytes()), code=409)


def test_late_work_is_marked_and_exams_take_no_files(campus):  # noqa: F811
    task = new_item(campus, kind="ASSIGNMENT", title="Old", due_at=(now() - timedelta(hours=1)).isoformat())
    assert hand(campus.student, f"{STUD}/items/{task}/submission", ("a.pdf", pdf_bytes()))["late"] is True
    # handed in after the due date: it cannot change any more
    hand(campus.student, f"{STUD}/items/{task}/submission", ("b.pdf", pdf_bytes()), code=409)
    hand(campus.student, f"{STUD}/items/{new_item(campus)}/submission", ("a.pdf", pdf_bytes()), code=409)


def test_deadlines_show_only_what_comes_next(campus):  # noqa: F811
    for title, days in (("Later", 9), ("Soon", 1), ("Past", -1)):
        new_item(campus, title=title, due_at=(now() + timedelta(days=days)).isoformat())
    new_item(campus, title="No date")
    assert [(d["title"], d["course_code"]) for d in campus.student.get(f"{STUD}/deadlines")] == [
        ("Soon", "NET1"), ("Later", "NET1")]
    assert campus.other_student.get(f"{STUD}/deadlines") == []


# ---------- announcements and rules for everything ----------

def test_announcements(campus):  # noqa: F811
    path = f"{PROF}/courses/{campus.course_id}/announcements"
    campus.professor.post(path, {"title": "Exam room", "text": "Hall B"}, 204)
    campus.other_professor.post(path, {"title": "x", "text": "y"}, 404)
    [news] = page(campus)["announcements"]
    assert (news["title"], news["text"]) == ("Exam room", "Hall B")
    campus.other_professor.delete(f"{PROF}/announcements/{news['announcement_id']}", 404)
    campus.professor.delete(f"{PROF}/announcements/{news['announcement_id']}")
    assert page(campus)["announcements"] == []


def test_outsiders_and_students_cannot_reach_course_management(campus):  # noqa: F811
    item = new_item(campus)
    campus.other_professor.get(f"{PROF}/courses/{campus.course_id}/gradebook", 404)
    campus.other_professor.post(f"{PROF}/courses/{campus.course_id}/items", {"kind": "EXAM", "title": "x"}, 404)
    campus.other_professor.post(f"{PROF}/items/{item}/publish", code=404)
    campus.student.get(f"{PROF}/courses/{campus.course_id}/gradebook", 403)
    campus.student.post(f"{PROF}/courses", {"code": "x", "title": "x"}, 403)
    page(campus, campus.other_student, 404)


def test_the_audit_log_names_no_student(campus, db):  # noqa: F811
    task = new_item(campus, kind="ASSIGNMENT")
    hand(campus.student, f"{STUD}/items/{task}/submission", ("a.pdf", pdf_bytes()))
    [p] = book(campus)["participants"]
    call(campus.professor, "PUT", f"{PROF}/items/{task}/grades", {"grades": [{"participant_id": p["participant_id"], "score": 1}]}, 204)
    campus.professor.delete(f"{PROF}/participants/{p['participant_id']}")
    rows = db.scalars(select(AuditLog).where(AuditLog.action.in_(
        ["GRADES_SAVED", "PARTICIPANT_REMOVED", "PARTICIPANTS_ADDED"]))).all()
    text = " ".join(f"{r.performed_by} {r.entity_id} {r.details}" for r in rows)
    assert len(rows) == 2 and p["participant_id"] not in text and str(campus.student.user.user_id) not in text


def test_the_migration_matches_the_models(migrated):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_schemas": True})
        changes = [c for c in compare_metadata(context, Base.metadata) if "alembic_version" not in str(c)]
    assert changes == []
