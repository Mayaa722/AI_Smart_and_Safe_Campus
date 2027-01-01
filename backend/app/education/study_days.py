"""Study days (update spec E3): the Cairo days of this month with a finished quiz, a Tutor question or a finished
timer round. A line with small gaps for the days without: it never starts again from zero, and nothing is lost.
Only the student sees it. Nothing new is saved: the days are read from what is already there."""
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from app.core.cairo_time import CAIRO_SQL, cairo_day, day_start
from app.education.models import AttemptStatus, QuizAttempt, Sender, StudyRound, TutorMessage, TutorSession


def _cairo_date(column):
    return cast(func.timezone(CAIRO_SQL, column), Date)


def study_days(db: Session, student_id: uuid.UUID, today: date | None = None) -> dict:
    today = today or cairo_day(datetime.now(timezone.utc))
    first = today.replace(day=1)
    start, end = day_start(first), day_start(today + timedelta(days=1))
    quiz = select(_cairo_date(QuizAttempt.submitted_at)).where(
        QuizAttempt.student_id == student_id, QuizAttempt.status == AttemptStatus.SUBMITTED.value,
        QuizAttempt.submitted_at >= start, QuizAttempt.submitted_at < end)
    asked = (select(_cairo_date(TutorMessage.sent_at))
             .join(TutorSession, TutorSession.session_id == TutorMessage.session_id)
             .where(TutorSession.student_id == student_id, TutorMessage.sender == Sender.STUDENT.value,
                    TutorMessage.sent_at >= start, TutorMessage.sent_at < end))
    rounds = select(StudyRound.day).where(StudyRound.student_id == student_id, StudyRound.day >= first,
                                          StudyRound.day <= today)
    days = set(db.scalars(quiz)) | set(db.scalars(asked)) | set(db.scalars(rounds))
    month = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    return {"month": first.isoformat()[:7], "today": today.isoformat(),
            "days": [{"day": d.isoformat(), "studied": d in days} for d in month],
            "count": sum(1 for d in month if d in days)}
