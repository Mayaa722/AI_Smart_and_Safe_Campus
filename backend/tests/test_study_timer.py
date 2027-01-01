"""Update spec D3: the study timer. Finished rounds saved once, on the Cairo day they ended (also after the laptop
slept), the limits from the one settings file, study time by day and by course for the student only."""
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core import limits
from app.core.cairo_time import CAIRO
from app.core.models import Role
from app.database import SessionLocal
from app.education import study_timer
from app.education.models import StudyRound
from tests.conftest import bearer
from tests.test_education import PROF, STUD, campus, fake_ai, published, ready, search  # noqa: F401

NOW = lambda: datetime.now(timezone.utc)  # noqa: E731


def _round(c, minutes=25, ended_at=None, round_id=None, lecture_id=None, caller=None, code=201):
    body = {"round_id": str(round_id or uuid.uuid4()), "lecture_id": lecture_id or c.lecture_id, "minutes": minutes,
            "ended_at": (ended_at or NOW()).isoformat()}
    return (caller or c.student).post(f"{STUD}/study-rounds", body, code)


def _count(db, student_id):
    db.rollback()
    return db.scalar(select(func.count()).select_from(StudyRound).where(StudyRound.student_id == student_id))


def test_the_limits_come_from_the_one_settings_file(published):
    got = published.student.get(f"{STUD}/timer")
    assert got["presets"] == [{"study": 15, "rest": 5}, {"study": 25, "rest": 5}, {"study": 50, "rest": 10}]
    assert got["default_study"] == limits.TIMER_DEFAULT_STUDY == 25
    assert got["own"] == {"study": {"min": 5, "max": 120, "step": 5}, "rest": {"min": 1, "max": 30, "step": 1}}
    assert got["rounds_in_a_set"] == 4 and got["long_rest"] == 20


def test_a_finished_round_is_saved_with_course_day_and_length(published, db):
    saved = _round(published, minutes=50)
    row = db.scalar(select(StudyRound))
    assert str(row.course_id) == published.course_id and str(row.lecture_id) == published.lecture_id
    assert row.minutes == 50 and saved["day"] == row.day.isoformat() == NOW().astimezone(CAIRO).date().isoformat()
    week = published.student.get(f"{STUD}/study-time")
    today = [d for d in week["days"] if d["day"] == week["today"]][0]
    assert today["rounds"] == [{"course_id": published.course_id, "minutes": 50}]
    assert week["courses"] == [{"course_id": published.course_id, "title": "Networks", "minutes": 50}]
    assert week["total"] == 50


def test_the_same_round_sent_twice_is_saved_once(published, db):
    round_id = uuid.uuid4()
    _round(published, round_id=round_id)
    _round(published, round_id=round_id)
    assert _count(db, published.student.user.user_id) == 1


def test_the_same_round_sent_at_the_same_moment_from_two_tabs_is_saved_once(published, db):
    round_id, ready_now, errors = uuid.uuid4(), threading.Barrier(2), []
    student_id, lecture_id = published.student.user.user_id, uuid.UUID(published.lecture_id)

    def send():
        try:
            with SessionLocal() as own:
                ready_now.wait()
                study_timer.save_round(own, student_id, round_id, lecture_id, 25, NOW())
        except Exception as error:  # pragma: no cover - shown below
            errors.append(error)

    threads = [threading.Thread(target=send) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and _count(db, student_id) == 1


def test_after_the_laptop_slept_the_round_goes_on_the_day_it_ended(published, db):
    # the round ended at 23:50 Cairo time yesterday; the laptop woke up and sent it today
    yesterday = NOW().astimezone(CAIRO).date() - timedelta(days=1)
    ended = datetime(yesterday.year, yesterday.month, yesterday.day, 23, 50, tzinfo=CAIRO)
    saved = _round(published, ended_at=ended)
    assert saved["day"] == yesterday.isoformat()


def test_a_round_that_ends_just_after_cairo_midnight_is_on_the_cairo_day(published):
    # 00:10 in Cairo is still the day before in UTC
    today = NOW().astimezone(CAIRO).date()
    ended = datetime(today.year, today.month, today.day, 0, 10, tzinfo=CAIRO)
    assert ended.astimezone(timezone.utc).date() == today - timedelta(days=1)
    assert _round(published, ended_at=ended.astimezone(timezone.utc))["day"] == today.isoformat()


def test_a_round_cant_end_in_the_future_but_a_slow_network_is_fine(published, db):
    _round(published, ended_at=NOW() + timedelta(seconds=limits.TIMER_GRACE_SECONDS - 30))
    _round(published, ended_at=NOW() + timedelta(seconds=limits.TIMER_GRACE_SECONDS + 60), code=422)
    _round(published, ended_at=NOW() - timedelta(days=study_timer.OLDEST_DAYS + 1), code=422)
    assert _count(db, published.student.user.user_id) == 1


def test_the_length_stays_inside_the_limits(published, db):
    _round(published, minutes=limits.TIMER_STUDY_MIN - 1, code=422)
    _round(published, minutes=limits.TIMER_STUDY_MAX + 1, code=422)
    body = {"round_id": str(uuid.uuid4()), "lecture_id": published.lecture_id, "minutes": 25,
            "ended_at": datetime.now().isoformat()}  # no time zone
    published.student.post(f"{STUD}/study-rounds", body, 422)
    _round(published, minutes=limits.TIMER_STUDY_MAX)
    assert _count(db, published.student.user.user_id) == 1


def test_only_a_lecture_the_student_can_open(published, db):
    _round(published, caller=published.other_student, code=404)  # not in the course
    _round(published, lecture_id=str(uuid.uuid4()), code=404)
    draft = published.professor.post(f"{PROF}/courses/{published.course_id}/lectures", {"title": "Draft"}, 201)
    _round(published, lecture_id=draft["lecture_id"], code=404)  # nothing published yet
    assert _count(db, published.student.user.user_id) == 0


def test_study_time_is_only_the_students_own(published, client, signed_in):
    _round(published, minutes=25)
    other = published.other_student.get(f"{STUD}/study-time")
    assert other["total"] == 0 and all(d["rounds"] == [] for d in other["days"])
    for role in (Role.PROFESSOR, Role.THERAPIST, Role.SECURITY):
        _, token = signed_in(role)
        for method, path in (("get", "study-time"), ("get", "timer"), ("post", "study-rounds")):
            response = getattr(client, method)(f"{STUD}/{path}", headers=bearer(token),
                                               **({"json": {}} if method == "post" else {}))
            assert response.status_code == 403, (role, path)


def test_the_week_runs_saturday_to_friday_in_cairo(published, db):
    assert study_timer.week_start(date(2027, 1, 2)) == date(2027, 1, 2)  # a Saturday
    assert study_timer.week_start(date(2027, 1, 8)) == date(2027, 1, 2)  # the Friday after
    assert study_timer.week_start(date(2027, 1, 1)) == date(2026, 12, 26)  # the Friday before
    student_id = published.student.user.user_id
    friday, saturday = date(2026, 12, 25), date(2026, 12, 26)
    for day, minutes in ((friday, 15), (saturday, 25), (saturday, 50)):
        db.add(StudyRound(round_id=uuid.uuid4(), student_id=student_id, lecture_id=uuid.UUID(published.lecture_id),
                          course_id=uuid.UUID(published.course_id), minutes=minutes, day=day,
                          ended_at=datetime(day.year, day.month, day.day, 12, tzinfo=CAIRO)))
    db.commit()
    week = study_timer.study_time(db, student_id, today=date(2026, 12, 31))
    assert week["week_start"] == "2026-12-26" and week["total"] == 75
    assert [len(d["rounds"]) for d in week["days"]] == [2, 0, 0, 0, 0, 0, 0]
    assert [r["minutes"] for r in week["days"][0]["rounds"]] == [25, 50]


def test_the_timer_is_education_data_only_and_never_reads_wellbeing():
    import ast
    from pathlib import Path
    tree = ast.parse((Path(__file__).resolve().parents[1] / "app/education/study_timer.py").read_text(encoding="utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any(m and m.startswith("app.wellbeing") for m in imported)
