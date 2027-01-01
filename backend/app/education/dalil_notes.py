"""Small notes from Dalil (update spec E1). Dalil talks about study, Joud about the student. The notes go through the
same pop-up call as Joud's, so they obey the same switch, the same quiet places and the same limit of two a day.

A note appears only when real data supports it. Left out, because there is no data for it:
- "A lecture was left halfway" (Nexora does not save the last slide a student read).
After a low grade Dalil stays quiet and Joud speaks. This file reads Education data only, never Well-being data.
The server sends which note and its values; the words are on the page, from texts/dalil-notes.json."""
import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core import limits
from app.core.cairo_time import cairo_day
from app.core.models import User
from app.education.lectures import Refused
from app.education.models import (AttemptStatus, CourseAssignment, Enrollment, EnrollmentStatus, Grade, GradeItem,
                                  HandIn, ItemComment, ItemKind, Lecture, Notification, Participant, Quiz, QuizAttempt,
                                  QuizMode, Submission)
from app.education.own_files import progress
from app.education.student import open_lecture

NEW_LECTURE_DAYS = 3  # "a new lecture is out": published in the last days and not opened from the bell
NOTES_DAYS = 7  # "the professor wrote notes": in the last week
QUIZ_WELL_HOURS = 24  # "a quiz went very well": a practice quiz finished in the last day
LOW_GRADE_QUIET_DAYS = 3  # after a low grade Dalil is quiet for these days


def _can_open(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> bool:
    try:
        open_lecture(db, student_id, lecture_id)
        return True
    except Refused:
        return False


def _active_items(student_id: uuid.UUID):
    return (select(GradeItem)
            .join(Enrollment, and_(Enrollment.course_id == GradeItem.course_id, Enrollment.student_id == student_id,
                                   Enrollment.status == EnrollmentStatus.ACTIVE.value))
            .where(GradeItem.shown_at.is_not(None)))


def low_grade_lately(db: Session, student_id: uuid.UUID, moment: datetime) -> bool:
    """A grade below the low mark, shown to the student in the last days. Read only to keep Dalil quiet."""
    rows = db.execute(
        select(Grade.score, GradeItem.max_score)
        .join(GradeItem, GradeItem.item_id == Grade.item_id)
        .join(Participant, and_(Participant.participant_id == Grade.participant_id,
                                Participant.student_id == student_id, Participant.removed_at.is_(None)))
        .where(GradeItem.published_at.is_not(None), GradeItem.shown_at.is_not(None),
               GradeItem.published_at >= moment - timedelta(days=LOW_GRADE_QUIET_DAYS))).all()
    return any(top and float(score) / float(top) < limits.LOW_GRADE_SHARE for score, top in rows)


def _professor(db: Session, course_id: uuid.UUID) -> str | None:
    return db.scalar(select(User.name).join(CourseAssignment, CourseAssignment.professor_id == User.user_id)
                     .where(CourseAssignment.course_id == course_id).order_by(User.name).limit(1))


def candidates(db: Session, student_id: uuid.UUID, moment: datetime, first_visit_today: bool) -> list[tuple[str, str, dict]]:
    """Every note that real data supports now, as (id, key, values), in the order of the spec's table."""
    if low_grade_lately(db, student_id, moment):
        return []
    today = cairo_day(moment)
    found: list[tuple[str, str, dict]] = []
    mine = progress(db, student_id)

    # the same concept was wrong twice (the student's own practice quizzes)
    for concept in mine["review"]:
        if concept["can_open"] and concept["answered"] - concept["correct"] >= limits.WRONG_TIMES_FOR_NOTE:
            found.append(("wrong_twice", f"dalil:wrong_twice:{concept['lecture_id']}:{concept['topic']}",
                          {"concept": concept["topic"], "lecture_id": concept["lecture_id"]}))
            break

    # a new lecture is out: its "published" notice in the bell, not opened yet
    for notice in db.scalars(select(Notification).where(
            Notification.user_id == student_id, Notification.kind == "PUBLISHED", Notification.read_at.is_(None),
            Notification.created_at >= moment - timedelta(days=NEW_LECTURE_DAYS)).order_by(Notification.created_at.desc())):
        lecture_id = (notice.link or {}).get("lecture_id")
        lecture = db.get(Lecture, uuid.UUID(lecture_id)) if lecture_id else None
        if lecture is None or lecture.course_id is None or not _can_open(db, student_id, lecture.lecture_id):
            continue
        professor = _professor(db, lecture.course_id)
        if professor:
            found.append(("new_lecture", f"dalil:new_lecture:{lecture.lecture_id}",
                          {"professor": professor, "number": lecture.sequence, "lecture": lecture.title,
                           "lecture_id": str(lecture.lecture_id)}))
            break

    items = db.scalars(_active_items(student_id)).all()
    handed = set(db.scalars(select(Submission.item_id).where(Submission.student_id == student_id)))
    # due tomorrow, and no file yet
    for item in sorted(items, key=lambda i: (i.due_at or moment, i.title)):
        if (item.kind == ItemKind.ASSIGNMENT.value and item.hand_in != HandIn.ELSEWHERE.value and item.due_at
                and item.item_id not in handed and cairo_day(item.due_at) == today + timedelta(days=1)):
            found.append(("due_tomorrow", f"dalil:due_tomorrow:{item.item_id}",
                          {"assignment": item.title, "item_id": str(item.item_id)}))
            break

    # the professor wrote notes on the student's work
    visible = {i.item_id for i in items}
    rows = db.execute(
        select(ItemComment.item_id, User.name, func.count(), func.max(ItemComment.created_at))
        .join(User, User.user_id == ItemComment.author_id)
        .where(ItemComment.student_id == student_id, ItemComment.author_id != student_id,
               ItemComment.created_at >= moment - timedelta(days=NOTES_DAYS))
        .group_by(ItemComment.item_id, User.name).order_by(func.max(ItemComment.created_at).desc())).all()
    for item_id, professor, count, newest in rows:
        if item_id in visible:
            found.append(("notes", f"dalil:notes:{item_id}:{newest.isoformat()}",
                          {"professor": professor, "count": count, "item_id": str(item_id)}))
            break

    # a quiz went very well: the newest practice quiz of the last day
    if mine["quizzes"]:
        last = mine["quizzes"][-1]
        if (last["submitted_at"] and last["submitted_at"] >= moment - timedelta(hours=QUIZ_WELL_HOURS)
                and last["max_score"] and last["score"] / last["max_score"] >= limits.GOOD_GRADE_SHARE):
            found.append(("quiz_well", f"dalil:quiz_well:{last['attempt_id']}",
                          {"right": round(last["score"]), "total": round(last["max_score"]),
                           "attempt_id": last["attempt_id"]}))

    # before the exam: a real exam in the calendar, and concepts to go back to
    review = [c for c in mine["review"] if c["can_open"]]
    for item in items:
        if (item.kind == ItemKind.EXAM.value and item.due_at and review
                and moment <= item.due_at <= moment + timedelta(days=limits.EXAM_CLOSE_DAYS)):
            found.append(("before_exam", f"dalil:before_exam:{item.item_id}:{today}", {"count": len(review)}))
            break

    # first visit of the day: a practice quiz the student started and did not finish
    if first_visit_today:
        started = db.scalar(select(QuizAttempt.quiz_id).join(Quiz, Quiz.quiz_id == QuizAttempt.quiz_id).where(
            QuizAttempt.student_id == student_id, QuizAttempt.status == AttemptStatus.IN_PROGRESS.value,
            Quiz.mode == QuizMode.SELF_PRACTICE.value).order_by(QuizAttempt.started_at.desc()).limit(1))
        if started:
            found.append(("first_visit", f"dalil:first_visit:{today}", {"quiz_id": str(started)}))
    return found
