"""Update spec E: Dalil's small notes (only from real data, the shared limit of two a day with Joud, quiet after a low
grade, quiet places, the pop-up switch), and study days (Cairo days, never from zero, the student's own only)."""
import ast
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.cairo_time import CAIRO, at, cairo_day
from app.core.models import Role
from app.education import dalil_notes, study_days
from app.education.models import (Grade, GradeItem, ItemComment, Notification, Participant, StudyRound, Submission)
from app.wellbeing import joud_around
from tests.conftest import bearer
from tests.test_dalil import _ask
from tests.test_education import PROF, STUD, campus, fake_ai, published, ready, search  # noqa: F401

APP = Path(__file__).resolve().parents[1] / "app"
UTC = timezone.utc
WB = "/wellbeing/student"


@pytest.fixture
def noon(monkeypatch):
    """Midday in Cairo, so Joud's "awake late" does not come first when the tests run at night."""
    moment = at(cairo_day(datetime.now(UTC)), 12)
    monkeypatch.setattr(joud_around, "now", lambda: moment)
    return moment


def _popups_on(c, client):
    r = client.put(f"{WB}/consent", json={"popups": True}, headers=c.student.headers)
    assert r.status_code == 200, r.text


def _popup(c, client, **params):
    r = client.get(f"{WB}/popup", params={"where": "home", **params}, headers=c.student.headers)
    assert r.status_code == 200, r.text
    return r.json()["popup"]


def _item(db, c, kind="ASSIGNMENT", due=None, title="Lab report 3", hand_in="FILE"):
    item = GradeItem(course_id=uuid.UUID(c.course_id), kind=kind, title=title, max_score=Decimal("10"), hand_in=hand_in,
                     shown_at=datetime.now(UTC), due_at=due)
    db.add(item)
    db.commit()
    return item


def _tomorrow_noon():
    tomorrow = cairo_day(datetime.now(UTC)) + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 12, tzinfo=CAIRO)


def _no_new_lecture(db):
    """The published lecture leaves a "new lecture" notice in the bell; these tests are about other notes."""
    db.query(Notification).delete()
    db.commit()


def _ids(db, c, first_visit=False):
    db.rollback()
    return [n for n, _, _ in dalil_notes.candidates(db, c.student.user.user_id, datetime.now(UTC), first_visit)]


# ---------- only from real data ----------

def test_no_data_no_note(published, db):
    _no_new_lecture(db)
    assert _ids(db, published) == []


def test_due_tomorrow_with_no_file_then_gone_after_the_file(published, db):
    _no_new_lecture(db)
    item = _item(db, published, due=_tomorrow_noon())
    notes = dalil_notes.candidates(db, published.student.user.user_id, datetime.now(UTC), False)
    assert [(n, v["assignment"]) for n, _, v in notes] == [("due_tomorrow", "Lab report 3")]
    db.add(Submission(item_id=item.item_id, student_id=published.student.user.user_id))
    db.commit()
    assert _ids(db, published) == []


def test_not_for_work_handed_in_elsewhere_or_due_later(published, db):
    _no_new_lecture(db)
    _item(db, published, due=_tomorrow_noon(), hand_in="ELSEWHERE")
    _item(db, published, due=_tomorrow_noon() + timedelta(days=2), title="Later")
    assert _ids(db, published) == []


def test_a_new_lecture_from_its_unread_notice(published, db):
    notice = db.scalar(select(Notification).where(Notification.user_id == published.student.user.user_id,
                                                  Notification.kind == "PUBLISHED"))
    assert notice is not None  # made when the professor published the summary
    notes = dalil_notes.candidates(db, published.student.user.user_id, datetime.now(UTC), False)
    assert notes[0][0] == "new_lecture" and notes[0][2]["lecture"] == "Lecture 3" and notes[0][2]["number"] == 1
    assert notes[0][2]["professor"] == published.professor.user.name
    notice.read_at = datetime.now(UTC)
    db.commit()
    assert "new_lecture" not in _ids(db, published)


def test_the_professors_notes_are_counted(published, db):
    db.query(Notification).delete()
    item = _item(db, published, due=datetime.now(UTC) - timedelta(days=3))
    for words in ("Good start", "Check part 2"):
        db.add(ItemComment(item_id=item.item_id, student_id=published.student.user.user_id,
                           author_id=published.professor.user.user_id, text=words))
    db.add(ItemComment(item_id=item.item_id, student_id=published.student.user.user_id,
                       author_id=published.student.user.user_id, text="My own question"))
    db.commit()
    notes = dalil_notes.candidates(db, published.student.user.user_id, datetime.now(UTC), False)
    assert [(n, v["count"]) for n, _, v in notes] == [("notes", 2)]


def test_before_the_exam_needs_a_real_exam_date(published, db):
    db.query(Notification).delete()
    db.commit()
    assert _ids(db, published) == []  # nothing to go back to, and no exam
    _item(db, published, kind="EXAM", due=datetime.now(UTC) + timedelta(days=3), title="Midterm")
    assert "before_exam" not in _ids(db, published)  # an exam, but no concept to go back to


def test_first_visit_needs_something_started(published, db):
    db.query(Notification).delete()
    db.commit()
    assert _ids(db, published, first_visit=True) == []


# ---------- quiet ----------

def test_after_a_low_grade_dalil_is_quiet(published, db):
    _item(db, published, due=_tomorrow_noon())
    assert "due_tomorrow" in _ids(db, published)
    person = Participant(course_id=uuid.UUID(published.course_id), student_id=published.student.user.user_id,
                         student_number="1", name="S", email=f"{uuid.uuid4().hex[:6]}@x.test")
    db.add(person)
    graded = GradeItem(course_id=uuid.UUID(published.course_id), kind="ASSIGNMENT", title="A0", max_score=Decimal("10"),
                       shown_at=datetime.now(UTC), published_at=datetime.now(UTC))
    db.add(graded)
    db.flush()
    db.add(Grade(item_id=graded.item_id, participant_id=person.participant_id, score=Decimal("4")))
    db.commit()
    assert _ids(db, published) == []


def test_notes_come_through_joud_s_call_with_its_switch_and_quiet_places(published, db, client, noon):
    _item(db, published, due=_tomorrow_noon())
    assert _popup(published, client) is None  # the pop-up switch is off: no note either
    _popups_on(published, client)
    for where in ("quiz", "read", "tutor"):
        assert _popup(published, client, where=where) is None
    assert _popup(published, client, timer="true") is None
    first = _popup(published, client)
    assert first["source"] == "dalil" and first["id"] in ("new_lecture", "due_tomorrow")
    rows = db.scalars(select(joud_around.PopupShown).where(
        joud_around.PopupShown.student_id == published.student.user.user_id)).all()
    assert [(r.source, r.counts) for r in rows] == [("dalil", True)]


def test_dalil_and_joud_share_two_a_day(published, db, client, monkeypatch):
    _item(db, published, due=_tomorrow_noon())
    _popups_on(published, client)
    late = at(cairo_day(datetime.now(UTC)), 1)  # after midnight in Cairo: Joud's "awake late" fits
    monkeypatch.setattr(joud_around, "now", lambda: late)
    shown = [_popup(published, client) for _ in range(4)]
    assert shown[0]["id"] == "awake_late" and shown[1]["source"] == "dalil"  # one at a time, Joud first
    assert shown[2] is None and shown[3] is None  # two a day, together


def test_a_note_is_shown_once(published, db, client, noon):
    _popups_on(published, client)
    first = _popup(published, client)
    assert first["id"] == "new_lecture"
    assert _popup(published, client) is None  # the same lecture is not noted again


def test_dalil_s_notes_never_read_wellbeing_data():
    tree = ast.parse((APP / "education/dalil_notes.py").read_text(encoding="utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any(m and m.startswith("app.wellbeing") for m in imported)


# ---------- study days ----------

def test_study_days_come_from_a_quiz_a_tutor_question_and_a_timer_round(published, db):
    student_id = published.student.user.user_id
    assert study_days.study_days(db, student_id)["count"] == 0
    _ask(published)  # a Tutor question today
    today = cairo_day(datetime.now(UTC))
    got = study_days.study_days(db, student_id)
    assert got["count"] == 1 and got["days"][-1] == {"day": today.isoformat(), "studied": True}
    if today.day > 2:
        earlier = today - timedelta(days=2)
        db.add(StudyRound(round_id=uuid.uuid4(), student_id=student_id, lecture_id=uuid.UUID(published.lecture_id),
                          course_id=uuid.UUID(published.course_id), minutes=25, day=earlier,
                          ended_at=datetime(earlier.year, earlier.month, earlier.day, 12, tzinfo=CAIRO)))
        db.commit()
        got = study_days.study_days(db, student_id)
        assert got["count"] == 2 and got["days"][-2]["studied"] is False  # a gap, and the line goes on


def test_study_days_are_cairo_days_and_a_gap_never_resets(published, db):
    student_id = published.student.user.user_id
    # a round that ended at 00:30 Cairo on the 3rd is on the 3rd, though it is still the 2nd in UTC
    day3 = date(2027, 3, 3)
    db.add(StudyRound(round_id=uuid.uuid4(), student_id=student_id, lecture_id=uuid.UUID(published.lecture_id),
                      course_id=uuid.UUID(published.course_id), minutes=25, day=day3,
                      ended_at=datetime(2027, 3, 3, 0, 30, tzinfo=CAIRO)))
    day1 = date(2027, 3, 1)
    db.add(StudyRound(round_id=uuid.uuid4(), student_id=student_id, lecture_id=uuid.UUID(published.lecture_id),
                      course_id=uuid.UUID(published.course_id), minutes=15, day=day1,
                      ended_at=datetime(2027, 3, 1, 20, tzinfo=CAIRO)))
    db.commit()
    got = study_days.study_days(db, student_id, today=date(2027, 3, 10))
    assert [d["studied"] for d in got["days"][:4]] == [True, False, True, False]
    assert got["count"] == 2 and len(got["days"]) == 10  # a missed day is a gap, the count never starts again
    assert study_days.study_days(db, student_id, today=date(2027, 4, 2))["count"] == 0  # a new month, a new line


def test_study_days_are_only_the_students_own(published, client, signed_in):
    _ask(published)
    assert published.other_student.get(f"{STUD}/study-days")["count"] == 0
    assert published.student.get(f"{STUD}/study-days")["count"] == 1
    for role in (Role.PROFESSOR, Role.THERAPIST, Role.SECURITY):
        _, token = signed_in(role)
        assert client.get(f"{STUD}/study-days", headers=bearer(token)).status_code == 403
