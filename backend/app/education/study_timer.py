"""The study timer (update spec D3): the limits the page uses, the finished rounds, and the student's study time.

The browser counts a round from its saved start time, so a tab that slept stays right; when a round is finished it
sends the round once, with the time it ended. The day of a round is the Cairo day it ended, not the day it was sent:
a laptop that slept through the end of a round still puts it on the right day. A round stopped early is not sent and
is never shown as a failure. Study time is only for the student: it is not a grade and professors get nothing."""
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import limits
from app.core.cairo_time import cairo_day
from app.education.lectures import Refused
from app.education.models import Course, StudyRound
from app.education.student import open_lecture

OLDEST_DAYS = 30  # a round that ended longer ago than this is not saved: no page can still hold it


def timer_limits() -> dict:
    """The one set of timer limits (texts/timer.json, kept in app/core/limits.py)."""
    return {
        "presets": [{"study": s, "rest": r} for s, r in limits.TIMER_PRESETS],
        "default_study": limits.TIMER_DEFAULT_STUDY,
        "own": {"study": {"min": limits.TIMER_STUDY_MIN, "max": limits.TIMER_STUDY_MAX, "step": limits.TIMER_STUDY_STEP},
                "rest": {"min": limits.TIMER_REST_MIN, "max": limits.TIMER_REST_MAX, "step": limits.TIMER_REST_STEP}},
        "rounds_in_a_set": limits.TIMER_ROUNDS_IN_A_SET,
        "long_rest": limits.TIMER_LONG_REST,
    }


def save_round(db: Session, student_id: uuid.UUID, round_id: uuid.UUID, lecture_id: uuid.UUID, minutes: int,
               ended_at: datetime, now: datetime | None = None) -> dict:
    """Saves one finished round. Sent twice (a slow network, two tabs): it is saved once."""
    now = now or datetime.now(timezone.utc)
    if ended_at.tzinfo is None:
        raise Refused("The end time needs a time zone", 422)
    if ended_at > now + timedelta(seconds=limits.TIMER_GRACE_SECONDS):
        raise Refused("A round can't end in the future", 422)
    if ended_at < now - timedelta(days=OLDEST_DAYS):
        raise Refused("This round is too old to save", 422)
    lecture, _ = open_lecture(db, student_id, lecture_id)  # the same 404 as the lecture page
    day = cairo_day(ended_at)
    db.execute(insert(StudyRound).values(
        round_id=round_id, student_id=student_id, lecture_id=lecture.lecture_id, course_id=lecture.course_id,
        minutes=minutes, ended_at=ended_at, day=day).on_conflict_do_nothing(index_elements=["round_id"]))
    db.commit()
    return {"day": day.isoformat()}


def week_start(day: date) -> date:
    """Saturday, the first day of the week in Egypt (the week in the picture runs Saturday to Friday)."""
    return day - timedelta(days=(day.weekday() - 5) % 7)


def study_time(db: Session, student_id: uuid.UUID, today: date | None = None) -> dict:
    """This week's finished rounds, by day and by course. Only the student's own."""
    today = today or cairo_day(datetime.now(timezone.utc))
    start = week_start(today)
    rows = db.execute(
        select(StudyRound.day, StudyRound.course_id, StudyRound.minutes, Course.title)
        .outerjoin(Course, Course.course_id == StudyRound.course_id)
        .where(StudyRound.student_id == student_id, StudyRound.day >= start, StudyRound.day < start + timedelta(days=7))
        .order_by(StudyRound.day, StudyRound.ended_at)).all()
    days = [{"day": (start + timedelta(days=i)).isoformat(), "rounds": []} for i in range(7)]
    courses: dict[str | None, dict] = {}
    for day, course_id, minutes, title in rows:
        key = str(course_id) if course_id else None
        days[(day - start).days]["rounds"].append({"course_id": key, "minutes": minutes})
        course = courses.setdefault(key, {"course_id": key, "title": title, "minutes": 0})
        course["minutes"] += minutes
    return {"week_start": start.isoformat(), "today": today.isoformat(), "days": days,
            "courses": sorted(courses.values(), key=lambda c: -c["minutes"]),
            "total": sum(c["minutes"] for c in courses.values())}
