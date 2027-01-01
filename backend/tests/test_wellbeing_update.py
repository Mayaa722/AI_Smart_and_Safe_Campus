"""Well-being update (Joud), part 2: Cairo days, one check-in a day, deleting a day or everything, the new switches
and what Joud already showed or asked."""
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.core.cairo_time import at, cairo_day, day_end, day_start
from app.core.models import Role, User
from app.core.seed import DEMO_SWITCHES, seed_demo_users, seed_demo_wellbeing
from app.database import SessionLocal
from app.wellbeing import consent
from app.wellbeing.models import CheckIn, StudentState, StudySchedule
from tests.conftest import bearer
from tests.test_education_models import TEST_PASSWORDS

ME = "/wellbeing/student"
UTC = timezone.utc


# ---------- Cairo time ----------

def test_cairo_days_in_winter_and_summer():
    assert cairo_day(datetime(2026, 12, 31, 21, 59, tzinfo=UTC)) == date(2026, 12, 31)  # 23:59 Cairo (UTC+2)
    assert cairo_day(datetime(2026, 12, 31, 22, 0, tzinfo=UTC)) == date(2027, 1, 1)  # midnight
    assert cairo_day(datetime(2026, 7, 10, 20, 59, tzinfo=UTC)) == date(2026, 7, 10)  # 23:59 Cairo (UTC+3)
    assert cairo_day(datetime(2026, 7, 10, 21, 0, tzinfo=UTC)) == date(2026, 7, 11)
    assert cairo_day(datetime(2026, 7, 10, 21, 0)) == date(2026, 7, 11)  # a time without zone is UTC


def test_the_days_when_the_clock_changes():
    assert day_end(date(2026, 4, 24)) - day_start(date(2026, 4, 24)) == timedelta(hours=23)  # summer time starts
    assert day_end(date(2026, 10, 29)) - day_start(date(2026, 10, 29)) == timedelta(hours=25)  # and ends
    assert day_end(date(2026, 4, 23)) == day_start(date(2026, 4, 24))
    assert at(date(2026, 7, 10), 19) == datetime(2026, 7, 10, 16, 0, tzinfo=UTC)  # 7 PM in summer
    assert at(date(2026, 12, 10), 19) == datetime(2026, 12, 10, 17, 0, tzinfo=UTC)  # 7 PM in winter


# ---------- one check-in a day ----------

@pytest.fixture
def student(client, signed_in):
    user, token = signed_in(Role.STUDENT)
    headers = bearer(token)

    def call(method, path, body=None, code=200):
        response = client.request(method, ME + path, json=body, headers=headers)
        assert response.status_code == code, response.text
        return response.json() if response.content else None

    call.id = user.user_id
    return call


def _hidden(db, student_id, when: datetime, day=None):
    """A row like the ones from before one-a-day: a second check-in on a day, with day = NULL."""
    row = CheckIn(check_in_id=uuid.uuid4(), student_id=student_id, mood=1, stress=5, submitted_at=when, day=day)
    db.add(row)
    db.commit()
    return row.check_in_id


def test_a_second_check_in_changes_the_first(student, db):
    first = student("POST", "/check-ins", {"mood": 1, "stress": 5}, 201)
    second = student("POST", "/check-ins", {"mood": 5, "stress": 1}, 201)
    assert second["check_in_id"] == first["check_in_id"]
    assert (second["mood"], second["stress"]) == (5, 1)
    assert second["submitted_at"] >= first["submitted_at"]
    db.rollback()
    assert db.scalar(select(func.count()).select_from(CheckIn)) == 1


def test_two_check_ins_at_the_same_moment_leave_one_row(make_user, db):
    user = make_user(Role.STUDENT)
    ready = threading.Barrier(2)
    errors = []

    def check_in(mood):
        try:
            with SessionLocal() as own:
                ready.wait()
                consent.add_check_in(own, user.user_id, mood, 3)
        except Exception as error:  # pragma: no cover - shown below
            errors.append(error)

    threads = [threading.Thread(target=check_in, args=(m,)) for m in (2, 4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    db.rollback()
    assert db.scalar(select(func.count()).select_from(CheckIn).where(CheckIn.student_id == user.user_id)) == 1


def test_older_extra_rows_of_a_day_are_not_shown(student, db):
    today = student("POST", "/check-ins", {"mood": 4, "stress": 2}, 201)
    _hidden(db, student.id, datetime.now(UTC) - timedelta(minutes=1))
    assert [c["check_in_id"] for c in student("GET", "/check-ins")] == [today["check_in_id"]]


def test_deleting_a_check_in_deletes_its_whole_cairo_day(student, db):
    # 10 Nov: the shown row at 17:00 Cairo, two hidden ones at 10:00 and at 00:30 Cairo (22:30 UTC the day before)
    shown = _hidden(db, student.id, datetime(2026, 11, 10, 15, 0, tzinfo=UTC), day=date(2026, 11, 10))
    _hidden(db, student.id, datetime(2026, 11, 10, 8, 0, tzinfo=UTC))
    _hidden(db, student.id, datetime(2026, 11, 9, 22, 30, tzinfo=UTC))
    day_before = _hidden(db, student.id, datetime(2026, 11, 9, 21, 30, tzinfo=UTC), day=date(2026, 11, 9))
    day_after = _hidden(db, student.id, datetime(2026, 11, 10, 22, 0, tzinfo=UTC), day=date(2026, 11, 11))
    student("DELETE", f"/check-ins/{shown}", code=204)
    db.rollback()
    left = set(db.scalars(select(CheckIn.check_in_id).where(CheckIn.student_id == student.id)))
    assert left == {day_before, day_after}


def test_deleting_a_hidden_row_deletes_its_day_too(student, db):
    shown = _hidden(db, student.id, datetime(2026, 11, 10, 15, 0, tzinfo=UTC), day=date(2026, 11, 10))
    hidden = _hidden(db, student.id, datetime(2026, 11, 10, 8, 0, tzinfo=UTC))
    student("DELETE", f"/check-ins/{hidden}", code=204)
    db.rollback()
    assert db.get(CheckIn, shown) is None


def test_another_student_cannot_delete_a_day(student, client, signed_in, db):
    shown = _hidden(db, student.id, datetime(2026, 11, 10, 15, 0, tzinfo=UTC), day=date(2026, 11, 10))
    _, token = signed_in(Role.STUDENT)
    assert client.delete(f"{ME}/check-ins/{shown}", headers=bearer(token)).status_code == 404
    db.rollback()
    assert db.get(CheckIn, shown) is not None


def test_delete_my_data_deletes_every_row_and_what_joud_asked(student, db):
    student("POST", "/check-ins", {"mood": 3, "stress": 3}, 201)
    _hidden(db, student.id, datetime(2026, 11, 10, 8, 0, tzinfo=UTC))
    student("POST", "/state/hello")
    student("PUT", "/consent", {"chat": True})
    chat = student("POST", "/chats", code=201)["conversation_id"]
    assert student("DELETE", "/data")["check_ins"] == 2
    db.rollback()
    assert db.scalar(select(func.count()).select_from(CheckIn).where(CheckIn.student_id == student.id)) == 0
    assert db.get(StudentState, student.id) is None
    student("GET", f"/chats/{chat}", code=404)
    assert student("GET", "/consent")["chat"] is True  # the record of what was allowed stays


def test_delete_my_data_deletes_a_saved_schedule_too(student, db):
    db.add(StudySchedule(student_id=student.id))
    db.commit()
    student("DELETE", "/data")
    db.rollback()
    assert db.scalar(select(func.count()).select_from(StudySchedule).where(StudySchedule.student_id == student.id)) == 0


# ---------- switches and what Joud asked ----------

def test_the_new_switches_start_off_and_can_change(student):
    assert {k: v for k, v in student("GET", "/consent").items() if k in ("grades", "streak", "reminder", "popups")} \
        == {"grades": False, "streak": False, "reminder": False, "popups": False}
    assert student("PUT", "/consent", {"streak": True, "trends": True})["streak"] is True
    student("PUT", "/consent", {"popups": "yes"}, 422)


def test_joud_asks_each_thing_once(student, db):
    assert student("GET", "/state") == {"hello": False, "streak": False, "reminder": False, "popups": False}
    assert student("POST", "/state/streak")["streak"] is True
    db.rollback()
    first = db.get(StudentState, student.id).streak_asked_at
    student("POST", "/state/streak")  # again: the first time stays
    db.rollback()
    db.expire_all()
    assert db.get(StudentState, student.id).streak_asked_at == first
    student("POST", "/state/anything", code=422)


@pytest.mark.parametrize("role", [Role.PROFESSOR, Role.THERAPIST, Role.SECURITY])
def test_only_students_reach_these_routes(client, signed_in, role):
    _, token = signed_in(role)
    for method, path in (("GET", "/state"), ("POST", "/state/hello"), ("DELETE", "/data"), ("GET", "/check-ins")):
        assert client.request(method, ME + path, headers=bearer(token)).status_code in (401, 403), (role, path)


def test_another_student_sees_nothing(student, client, signed_in):
    student("POST", "/state/hello")
    student("POST", "/check-ins", {"mood": 3, "stress": 3}, 201)
    _, token = signed_in(Role.STUDENT)
    assert client.get(f"{ME}/state", headers=bearer(token)).json()["hello"] is False
    assert client.get(f"{ME}/check-ins", headers=bearer(token)).json() == []


# ---------- demo seed ----------

def test_the_seed_turns_joud_on_only_for_the_demo_student(db, make_user):
    other = make_user(Role.STUDENT)
    seed_demo_users(db, settings.model_copy(update=TEST_PASSWORDS))
    seed_demo_wellbeing(db)
    demo = db.scalar(select(User).where(User.email == "student@campus.test"))
    assert all(consent.current(db, demo.user_id)[name] for name in DEMO_SWITCHES)
    assert not any(consent.current(db, other.user_id).values())
    seed_demo_wellbeing(db)  # twice: nothing new
