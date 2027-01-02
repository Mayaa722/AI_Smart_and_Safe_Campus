"""Well-being update, part 4: Joud's activities, "Did this help?", private writing, and the pop-ups around Nexora."""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.config import settings
from app.core.cairo_time import at
from app.core.models import Role
from app.education.models import (Course, Enrollment, Grade, GradeItem, Participant, Submission)
from app.wellbeing import activities, joud_around
from app.wellbeing.models import ActivityFeedback, CheckIn, JournalEntry, PopupShown
from tests.conftest import bearer

ME = "/wellbeing/student"
UTC = timezone.utc


@pytest.fixture
def student(client, signed_in, db):
    activities.copy_to_database(db)
    user, token = signed_in(Role.STUDENT)
    headers = bearer(token)

    def call(method, path, body=None, code=200):
        response = client.request(method, ME + path, json=body, headers=headers)
        assert response.status_code == code, response.text
        return response.json() if response.content else None

    call.id = user.user_id
    call.user = user
    return call


@pytest.fixture
def demo(monkeypatch):
    """Waiting activities are shown only while DEMO_MODE is on (activities.visible, Maya 2027-01-02)."""
    monkeypatch.setattr(settings, "demo_mode", True)


@pytest.fixture
def clock(monkeypatch):
    def set_to(moment: datetime):
        monkeypatch.setattr(joud_around, "now", lambda: moment)
        monkeypatch.setattr("app.wellbeing.streak.now", lambda: moment)
        monkeypatch.setattr("app.wellbeing.consent.now", lambda: moment)
    return set_to


def popup(student, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return student("GET", f"/popup?{query}")["popup"]


# ---------- activities ----------

def test_the_activities_are_the_approved_list_and_wait_for_the_therapist(student, demo):
    listed = student("GET", "/activities?every=true")
    titles = {a["title"] for a in listed}
    assert {"Slow breathing", "Five senses", "Short walk", "Light the lamps", "A quiet story",
            "Put the worry in a box"} <= titles
    assert all(a["approved_by"] is None for a in listed)  # nobody approved them yet: listed for Maya
    assert all(set(a["feelings"]) <= set(activities.FEELINGS) for a in listed)


def test_did_this_help_is_kept_and_shows_what_helped_last_time(student, db, demo):
    story = next(a for a in student("GET", "/activities?every=true") if a.get("key") == "story")
    student("POST", f"/activities/{story['activity_id']}/feedback", {"answer": "YES"}, 201)
    student("POST", f"/activities/{story['activity_id']}/feedback", {"answer": "maybe"}, 422)
    student("POST", f"/activities/{uuid.uuid4()}/feedback", {"answer": "YES"}, 404)
    assert next(a for a in student("GET", "/activities?every=true") if a.get("key") == "story")["helped_last"] is True


def test_private_writing_is_kept_only_when_chosen_and_encrypted(student, db):
    assert student("GET", "/journal") == []
    entry = student("POST", "/journal", {"text": "the exam on Sunday", "kind": "worry"}, 201)
    stored = db.execute(select(JournalEntry.encrypted_text).where(JournalEntry.student_id == student.id)).scalar_one()
    assert stored == "worry\nthe exam on Sunday"  # read through the encrypted column type
    raw = db.execute(text("SELECT encrypted_text FROM wellbeing.journal_entry")).scalar_one()
    assert b"Sunday" not in bytes(raw) and b"worry" not in bytes(raw)  # the database itself holds it encrypted
    assert student("GET", "/journal")[0]["text"] == "the exam on Sunday"
    student("DELETE", f"/journal/{entry['entry_id']}", code=204)
    assert student("GET", "/journal") == []


def test_delete_my_data_deletes_the_new_data_of_part_4(student, db, demo):
    story = next(a for a in student("GET", "/activities?every=true") if a.get("key") == "story")
    student("POST", f"/activities/{story['activity_id']}/feedback", {"answer": "A_LITTLE"}, 201)
    student("POST", "/journal", {"text": "milk, bread", "kind": "list"}, 201)
    student("PUT", "/consent", {"popups": True})
    joud_around.record(db, student.id, "awake_late:2027-01-01", "joud", True, datetime.now(UTC))
    db.commit()
    student("DELETE", "/data")
    db.rollback()
    for table in (ActivityFeedback, JournalEntry, PopupShown):
        assert db.scalar(select(func.count()).select_from(table).where(table.student_id == student.id)) == 0


# ---------- pop-ups ----------

def test_no_popup_while_the_switch_is_off(student, clock):
    clock(at(date(2027, 3, 3), 1))  # after midnight: "awake late" would fit
    assert popup(student, where="home") is None
    student("PUT", "/consent", {"popups": True})
    assert popup(student, where="home")["id"] == "awake_late"


def test_never_during_a_quiz_read_mode_the_tutor_or_a_timer_round(student, clock):
    student("PUT", "/consent", {"popups": True})
    clock(at(date(2027, 3, 3), 1))
    for where in ("quiz", "read", "tutor"):
        assert popup(student, where=where) is None
    assert popup(student, where="home", timer="true") is None
    assert popup(student, where="home")["id"] == "awake_late"


def test_at_most_two_a_day_shared_with_dalil_and_each_one_once(student, db, clock):
    student("PUT", "/consent", {"popups": True})
    moment = at(date(2027, 3, 3), 1)
    clock(moment)
    joud_around.record(db, student.id, "dalil:continue:x", "dalil", True, moment)  # a note from Dalil
    db.commit()
    assert popup(student, where="home")["id"] == "awake_late"  # the second of the day
    assert popup(student, where="home", studied=120) is None  # a third is not shown
    clock(at(date(2027, 3, 4), 1))
    assert popup(student, where="home")["id"] == "awake_late"  # a new day
    assert popup(student, where="home") is None  # each one once: the same pop-up is not shown again that day
    assert db.scalar(select(func.count()).select_from(PopupShown).where(PopupShown.student_id == student.id)) == 3


def test_the_popup_after_an_emergency_does_not_count_and_the_switch_still_rules(student, db, clock, monkeypatch):
    moment = at(date(2027, 3, 3), 1)
    clock(moment)
    incident = uuid.uuid4()
    monkeypatch.setattr(joud_around, "_emergencies_over", lambda db, user_id, moment: [incident])
    assert popup(student, where="home") is None  # pop-ups off: none at all, also not this one
    student("PUT", "/consent", {"popups": True})
    for key in ("a", "b"):
        joud_around.record(db, student.id, f"dalil:{key}", "dalil", True, moment)
    db.commit()
    assert popup(student, where="home")["id"] == "emergency_over"  # the limit is reached, and it still comes
    assert popup(student, where="home") is None  # once, and then the limit holds


def test_closed_twice_means_quiet_until_tomorrow(student, db, clock):
    student("PUT", "/consent", {"popups": True})
    moment = at(date(2027, 3, 3), 1)
    clock(moment)
    first = popup(student, where="home")
    student("POST", f"/popup/{first['shown_id']}/close", {"with_x": True}, 204)
    shown = joud_around.record(db, student.id, "other:1", "joud", False, moment)
    db.commit()
    student("POST", f"/popup/{shown}/close", {"with_x": True}, 204)
    assert not joud_around.may_show(db, student.id, date(2027, 3, 3), counts=False)


def test_the_long_study_popup_is_off_during_a_timer(student, clock):
    student("PUT", "/consent", {"popups": True})
    clock(at(date(2027, 3, 3), 11))
    assert popup(student, where="lecture", studied=95, timer="true") is None
    assert popup(student, where="lecture", studied=95)["id"] == "long_study"


def test_very_low_yesterday_comes_first_and_needs_the_reminder_switch(student, db, clock):
    student("PUT", "/consent", {"popups": True})
    clock(at(date(2027, 3, 2), 12))
    student("POST", "/check-ins", {"mood": 1, "stress": 5}, 201)
    clock(at(date(2027, 3, 3), 1))
    assert popup(student, where="home")["id"] == "awake_late"  # reminders are off
    db.query(PopupShown).delete()
    db.commit()
    student("PUT", "/consent", {"reminder": True})
    assert popup(student, where="home")["id"] == "very_low_yesterday"


# ---------- grades: only with the switch, only after opening, below 50% of the maximum ----------

def _course_with_grade(db, student, score, top=Decimal("10"), published=True):
    course = Course(course_id=uuid.uuid4(), title="Test course", code=f"T{uuid.uuid4().hex[:6]}")
    db.add(course)
    db.flush()
    db.add(Enrollment(student_id=student.id, course_id=course.course_id))
    person = Participant(course_id=course.course_id, student_id=student.id, student_number=uuid.uuid4().hex[:8],
                         name="S", email=f"{uuid.uuid4().hex[:6]}@x.test")
    db.add(person)
    item = GradeItem(course_id=course.course_id, kind="ASSIGNMENT", title="A1", max_score=top,
                     shown_at=datetime.now(UTC), published_at=datetime.now(UTC) if published else None)
    db.add(item)
    db.flush()
    if score is not None:
        db.add(Grade(item_id=item.item_id, participant_id=person.participant_id, score=score))
    db.commit()
    return course, item


def test_a_low_grade_only_with_the_switch_after_opening_it(student, db, clock):
    course, item = _course_with_grade(db, student, Decimal("4"))
    student("PUT", "/consent", {"popups": True})
    clock(at(date(2027, 3, 3), 11))
    assert popup(student, where="grades", course=course.course_id) is None  # switch off
    student("PUT", "/consent", {"grades": True})
    assert popup(student, where="home") is None  # not opened yet
    shown = popup(student, where="grades", course=course.course_id)
    assert shown["id"] == "low_grade" and set(shown) == {"shown_id", "id"}  # no grade, no course in it
    key = db.scalar(select(PopupShown.key).where(PopupShown.student_id == student.id))
    assert key == f"low_grade:{item.item_id}" and "4" not in key.split(":")[0]


def test_half_of_the_maximum_is_not_low_and_a_missing_grade_is_not_low(student, db, clock):
    student("PUT", "/consent", {"popups": True, "grades": True})
    clock(at(date(2027, 3, 3), 11))
    course, _ = _course_with_grade(db, student, Decimal("5"))
    assert popup(student, where="grades", course=course.course_id) is None
    course, _ = _course_with_grade(db, student, None)
    assert popup(student, where="grades", course=course.course_id) is None
    course, _ = _course_with_grade(db, student, Decimal("2"), published=False)  # not shown by the professor
    assert popup(student, where="grades", course=course.course_id) is None


def test_no_popup_while_an_emergency_is_on(student, db, clock, monkeypatch):
    student("PUT", "/consent", {"popups": True})
    clock(at(date(2027, 3, 3), 1))
    monkeypatch.setattr(joud_around, "emergency_on", lambda db, user_id: True)
    assert popup(student, where="home") is None


@pytest.mark.parametrize("role", [Role.PROFESSOR, Role.THERAPIST, Role.SECURITY])
def test_only_the_student_gets_popups_activities_and_writing(client, signed_in, role):
    _, token = signed_in(role)
    for method, path in (("GET", "/popup"), ("GET", "/activities"), ("GET", "/journal"),
                         ("POST", f"/popup/{uuid.uuid4()}/close")):
        assert client.request(method, ME + path, headers=bearer(token), json={}).status_code in (401, 403)


def test_another_student_can_not_close_or_read(student, client, signed_in, db):
    entry = student("POST", "/journal", {"text": "mine", "kind": "list"}, 201)
    _, token = signed_in(Role.STUDENT)
    other = bearer(token)
    assert client.get(ME + "/journal", headers=other).json() == []
    assert client.delete(f"{ME}/journal/{entry['entry_id']}", headers=other).status_code == 404
