"""What Nexora added: draft assignments, several files, questions answered in Nexora, review timing, private comments,
the bell, course pictures, saved light/dark and language, and the dashboards' data."""
import json
from datetime import timedelta

from sqlalchemy import select

from app.core.service import now
from app.education.models import Notification
from tests.education_fakes import pdf_bytes
from tests.test_education import PROF, STUD, campus, fake_ai, make_content, published, ready, search  # noqa: F401
from tests.test_education_courses import book, call, hand, new_item, page

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
QUESTIONS = [{"text": "2 + 2?", "options": ["3", "4"], "correct": 1, "points": 2},
             {"text": "Capital of Egypt?", "options": ["Cairo", "Giza", "Aswan"], "correct": 0, "points": 3}]


def assignment(campus, **values):  # noqa: F811
    return new_item(campus, **{"kind": "ASSIGNMENT", "title": "Report", **values})


def bell(caller):
    return caller.get("/education/notifications")


# ---------- drafts ----------

def test_students_never_get_a_draft(campus):  # noqa: F811
    due = (now() + timedelta(days=3)).isoformat()
    draft = assignment(campus, show=False, due_at=due, title="Secret plan")
    assert page(campus)["items"] == [] and campus.student.get(f"{STUD}/deadlines") == []
    assert campus.student.get(f"{STUD}/items") == [] and "Secret plan" not in json.dumps(page(campus))
    campus.student.get(f"{STUD}/items/{draft}", 404)
    hand(campus.student, f"{STUD}/items/{draft}/submission", ("a.pdf", pdf_bytes()), code=404)
    campus.professor.post(f"{PROF}/items/{draft}/publish", code=409)  # grades of a draft cannot be shown
    assert [i["title"] for i in campus.professor.get(f"{PROF}/items")] == ["Secret plan"]
    call(campus.professor, "PATCH", f"{PROF}/items/{draft}", {"show": True})
    assert [i["title"] for i in campus.student.get(f"{STUD}/deadlines")] == ["Secret plan"]
    hand(campus.student, f"{STUD}/items/{draft}/submission", ("a.pdf", pdf_bytes()))
    call(campus.professor, "PATCH", f"{PROF}/items/{draft}", {"show": False}, 409)  # work exists


# ---------- files ----------

def test_files_change_until_the_due_date_and_only_allowed_types(campus):  # noqa: F811
    task = assignment(campus, due_at=(now() + timedelta(days=1)).isoformat())
    path = f"{STUD}/items/{task}/submission"
    hand(campus.student, path, ("a.pdf", pdf_bytes()), ("b.zip", b"PK\x03\x04x"))
    hand(campus.student, path, ("c.zip", b"not a zip"), code=422)
    hand(campus.student, path, *[(f"{n}.pdf", pdf_bytes()) for n in range(11)], code=422)
    mine = campus.student.get(f"{STUD}/items/{task}")
    assert [f["file_name"] for f in mine["submission"]["files"]] == ["a.pdf", "b.zip"]
    work = campus.professor.get(f"{PROF}/items/{task}/work")
    assert [len(s["submission"]["files"]) for s in work["students"]] == [2]
    archive = campus.professor.client.get(f"{PROF}/items/{task}/files.zip", headers=campus.professor.headers)
    assert archive.status_code == 200 and archive.content.startswith(b"PK")
    campus.other_professor.get(f"{PROF}/items/{task}/work", 404)


def test_the_professors_file_reaches_only_students_of_the_course(campus):  # noqa: F811
    task = assignment(campus)
    item = campus.professor.client.put(f"{PROF}/items/{task}/file", headers=campus.professor.headers,
                                       files={"file": ("brief.pdf", pdf_bytes())}).json()
    assert item["file"]["file_name"] == "brief.pdf"
    got = campus.student.client.get(f"{STUD}/items/{task}/file", headers=campus.student.headers)
    assert got.status_code == 200 and got.content.startswith(b"%PDF-")
    assert campus.other_student.client.get(f"{STUD}/items/{task}/file",
                                           headers=campus.other_student.headers).status_code == 404


# ---------- questions answered in Nexora ----------

def test_questions_are_marked_and_right_answers_wait_for_the_due_date(campus):  # noqa: F811
    due = (now() + timedelta(days=2)).isoformat()
    task = assignment(campus, hand_in="QUESTIONS", questions=QUESTIONS, due_at=due, review_from="HANDED_IN")
    assert book(campus)["items"][0]["max_score"] == 5
    page_ = campus.student.get(f"{STUD}/items/{task}")
    assert all("correct" not in q for q in page_["questions"]) and "correct" not in json.dumps(page_["questions"])
    ids = [q["question_id"] for q in page_["questions"]]
    campus.student.post(f"{STUD}/items/{task}/answers", {"answers": {ids[0]: 1}}, 422)  # every question
    campus.student.post(f"{STUD}/items/{task}/answers", {"answers": {ids[0]: 1, ids[1]: 2}})
    campus.student.post(f"{STUD}/items/{task}/answers", {"answers": {ids[0]: 0, ids[1]: 0}}, 409)  # no change
    after = campus.student.get(f"{STUD}/items/{task}")
    assert after["review_open"] and after["answers"] == {ids[0]: 1, ids[1]: 2}
    assert not after["right_answers_shown"] and all("correct" not in q for q in after["questions"])
    assert after["grade"] is None  # marked, but hidden until the grades are shown
    [student] = campus.professor.get(f"{PROF}/items/{task}/work")["students"]
    assert student["grade"]["score"] == 2
    detail = campus.professor.get(f"{PROF}/items/{task}/work/{student['participant_id']}")
    assert [q["correct"] for q in detail["questions"]] == [1, 0]
    call(campus.professor, "PATCH", f"{PROF}/items/{task}", {"questions": QUESTIONS[:1]}, 409)
    call(campus.professor, "PATCH", f"{PROF}/items/{task}", {"due_at": (now() - timedelta(minutes=1)).isoformat()})
    assert campus.student.get(f"{STUD}/items/{task}")["right_answers_shown"]


def test_review_opens_when_the_professor_chose(campus):  # noqa: F811
    task = assignment(campus, review_from="GRADES_SHOWN", hand_in="QUESTIONS", questions=QUESTIONS,
                      due_at=(now() - timedelta(hours=1)).isoformat())
    ids = [q["question_id"] for q in campus.student.get(f"{STUD}/items/{task}")["questions"]]
    campus.student.post(f"{STUD}/items/{task}/answers", {"answers": {ids[0]: 1, ids[1]: 0}})
    closed = campus.student.get(f"{STUD}/items/{task}")
    assert not closed["review_open"] and closed["answers"] == {} and not closed["right_answers_shown"]
    campus.professor.post(f"{PROF}/items/{task}/publish")
    opened = campus.student.get(f"{STUD}/items/{task}")
    assert opened["review_open"] and opened["right_answers_shown"] and opened["grade"]["score"] == 5


# ---------- grades ----------

def test_a_changed_grade_is_hidden_again_and_points_lock_after_grading(campus):  # noqa: F811
    item = new_item(campus)
    [p] = book(campus)["participants"]
    grades = f"{PROF}/items/{item}/grades"
    call(campus.professor, "PUT", grades, {"grades": [{"participant_id": p["participant_id"], "score": 10}]}, 204)
    campus.professor.post(f"{PROF}/items/{item}/publish")
    call(campus.professor, "PUT", grades, {"grades": [{"participant_id": p["participant_id"], "score": 10}]}, 204)
    assert page(campus)["items"][0]["grade"]["score"] == 10  # the same grade again changes nothing
    call(campus.professor, "PUT", grades, {"grades": [{"participant_id": p["participant_id"], "score": 12}]}, 204)
    assert page(campus)["items"][0]["grade"] is None and book(campus)["items"][0]["published_at"] is None
    call(campus.professor, "PATCH", f"{PROF}/items/{item}", {"max_score": 30}, 409)


# ---------- comments ----------

def test_comments_stay_between_one_student_and_the_professor(campus, db):  # noqa: F811
    task = assignment(campus)
    campus.professor.post(f"{PROF}/courses/{campus.course_id}/participants",
                          {"student_number": "77", "name": "Other", "email": campus.other_student.user.email})
    campus.student.post(f"{STUD}/items/{task}/comments", {"text": "Can I use Python?"})
    campus.other_student.post(f"{STUD}/items/{task}/comments", {"text": "x"}, 404)  # not enrolled
    mine = next(p for p in book(campus)["participants"] if p["email"] == campus.student.user.email)
    thread = campus.professor.post(f"{PROF}/items/{task}/work/{mine['participant_id']}/comments", {"text": "Yes."})
    assert [(c["text"], c["from_professor"]) for c in thread] == [("Can I use Python?", False), ("Yes.", True)]
    assert [c["text"] for c in campus.student.get(f"{STUD}/items/{task}")["comments"]] == ["Can I use Python?", "Yes."]
    campus.other_professor.post(f"{PROF}/items/{task}/work/{mine['participant_id']}/comments", {"text": "x"}, 404)


# ---------- the bell ----------

def test_the_bell_reaches_only_the_right_people(campus, db):  # noqa: F811
    campus.professor.post(f"{PROF}/courses/{campus.course_id}/announcements", {"title": "Room", "text": "B2"}, 204)
    [news] = bell(campus.student)["notifications"]
    assert news["kind"] == "ANNOUNCEMENT" and news["link"]["tab"] == "announcements"
    assert bell(campus.other_student)["notifications"] == [] and bell(campus.professor)["unread"] == 0
    task = assignment(campus)
    hand(campus.student, f"{STUD}/items/{task}/submission", ("a.pdf", pdf_bytes()))
    hand(campus.student, f"{STUD}/items/{task}/submission", ("b.pdf", pdf_bytes()))  # the same student again
    [line] = bell(campus.professor)["notifications"]
    assert line["title"] == "1 student handed in Report" and bell(campus.other_professor)["unread"] == 0
    other = db.scalar(select(Notification).where(Notification.user_id == campus.student.user.user_id))
    campus.professor.post("/education/notifications/read", {"ids": [str(other.notification_id)]}, 204)
    assert bell(campus.student)["unread"] == 1  # somebody else's notification is not touched
    campus.student.post("/education/notifications/read", {}, 204)
    assert bell(campus.student)["unread"] == 0


def test_a_published_text_and_a_draft_ready_ring_the_bell(published):  # noqa: F811
    c = published
    assert any(n["kind"] == "PUBLISHED" for n in bell(c.student)["notifications"])
    assert any(n["kind"] == "DRAFT_READY" for n in bell(c.professor)["notifications"])
    [item] = c.student.get(f"{STUD}/published")
    assert item["approved_by"] == c.professor.user.name and item["course"] == "Networks"
    lecture = c.student.get(f"{STUD}/lectures/{c.lecture_id}")
    assert lecture["content"][0]["approved_by"] == c.professor.user.name


# ---------- review studio ----------

def test_a_rejected_draft_keeps_why_and_a_new_draft_says_what_to_change(published):  # noqa: F811
    c = published
    rejected = c.professor.post(f"{PROF}/content/{c.content_id}/reject", {"note": "Shorter, please"})
    assert rejected["status"] == "REJECTED" and rejected["review_note"] == "Shorter, please"
    answer = c.professor.post(f"{PROF}/lectures/{c.lecture_id}/content",
                              {"content_type": "SUMMARY", "note": "Shorter, please"}, 202)
    new = c.professor.get(f"{PROF}/content/{c.professor.done(answer)['content_id']}")
    assert new["review_note"] == "Shorter, please" and new["status"] == "VALIDATED"


# ---------- dashboards ----------

def test_the_professor_dashboard(published):  # noqa: F811
    c = published
    c.professor.done(make_content(c.professor, c.lecture_id))
    task = new_item(c, kind="ASSIGNMENT", title="Lab")
    hand(c.student, f"{STUD}/items/{task}/submission", ("a.pdf", pdf_bytes()))
    board = c.professor.get(f"{PROF}/overview")
    [course] = board["courses"]
    assert (course["lectures"], course["with_summary"], course["students"]) == (1, 1, 1)
    assert [d["status"] for d in board["drafts"]] == ["VALIDATED"]
    assert [(t["title"], t["to_grade"]) for t in board["to_grade"]] == [("Lab", 1)]
    assert c.other_professor.get(f"{PROF}/overview") == {"courses": [], "drafts": [], "to_grade": []}


# ---------- course pictures ----------

def test_course_pictures(campus):  # noqa: F811
    path = f"{PROF}/courses/{campus.course_id}/picture"
    assert call(campus.professor, "PUT", path, {"picture": "GRID"})["picture"] == "GRID"
    call(campus.other_professor, "PUT", path, {"picture": "GRID"}, 404)
    call(campus.professor, "PUT", path, {"picture": "UPLOAD"}, 422)

    def upload(caller, name, data):
        return caller.client.post(path, headers=caller.headers, files={"file": (name, data)})

    assert upload(campus.professor, "x.png", b"GIF89a" + b"\x00" * 10).status_code == 422
    assert upload(campus.professor, "x.gif", PNG).status_code == 422
    assert upload(campus.professor, "big.png", PNG + b"\x00" * (2 * 1024 * 1024)).status_code == 413
    assert upload(campus.student, "x.png", PNG).status_code == 403
    course = upload(campus.professor, "x.png", PNG).json()
    assert course["picture"] == "UPLOAD" and course["picture_version"]
    picture = f"/education/courses/{campus.course_id}/picture"
    for caller, code in ((campus.student, 200), (campus.professor, 200), (campus.other_student, 404),
                         (campus.other_professor, 404)):
        assert caller.client.get(picture, headers=caller.headers).status_code == code
    assert call(campus.professor, "PUT", path, {"picture": None})["picture"] is None


def test_the_professor_opens_one_item_with_its_right_answers(campus):  # noqa: F811
    task = assignment(campus, hand_in="QUESTIONS", questions=QUESTIONS)
    item = campus.professor.get(f"{PROF}/items/{task}")
    assert [q["correct"] for q in item["questions"]] == [1, 0] and item["has_work"] is False
    campus.other_professor.get(f"{PROF}/items/{task}", 404)
    ids = [q["question_id"] for q in campus.student.get(f"{STUD}/items/{task}")["questions"]]
    campus.student.post(f"{STUD}/items/{task}/answers", {"answers": {ids[0]: 1, ids[1]: 0}})
    assert campus.professor.get(f"{PROF}/items/{task}")["has_work"] is True


def test_the_students_course_list_has_professors_and_last_opened(campus):  # noqa: F811
    [course] = campus.student.get(f"{STUD}/courses")
    assert course["professors"] and course["last_opened_at"] is None and course["lectures"] == 0
    campus.student.get(f"{STUD}/courses/{campus.course_id}")
    assert campus.student.get(f"{STUD}/courses")[0]["last_opened_at"] is not None


# ---------- light, dark and language follow the account ----------

def test_preferences_follow_the_account(campus):  # noqa: F811
    me = call(campus.student, "PUT", "/auth/campus/preferences", {"theme": "dark", "language": "ar"})
    assert (me["theme"], me["language"]) == ("dark", "ar")
    assert campus.student.get("/auth/campus/me")["theme"] == "dark"
    call(campus.student, "PUT", "/auth/campus/preferences", {"theme": "blue"}, 422)
