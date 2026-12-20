"""Exams, assignments, grades and announcements of a course.

- Grades are hidden until the professor publishes them, one exam or assignment at a time.
- A student sees only their own grades and files. Of the other students they see the names, nothing else.
- Work can be handed in after the due date and is then marked late. It is closed once the grades are published.
"""
import logging
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import User
from app.core.service import audit, now
from app.education import lectures, participants, sheets, student
from app.education.lectures import Refused, file_path, my_course
from app.education.models import (Announcement, Course, CourseAssignment, Grade, GradeItem, ItemKind, Participant,
                                  Submission)

logger = logging.getLogger(__name__)


# ---------- professor: exams and assignments ----------

def my_item(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, lock: bool = False) -> GradeItem:
    item = db.get(GradeItem, item_id, with_for_update=lock)
    if item is None or db.get(CourseAssignment, (item.course_id, professor_id)) is None:
        raise Refused("Unknown exam or assignment", 404)
    return item


def items_of(db: Session, course_id: uuid.UUID) -> list[GradeItem]:
    return list(db.scalars(select(GradeItem).where(GradeItem.course_id == course_id)
                           .order_by(GradeItem.due_at.nulls_last(), GradeItem.created_at)))


def item_view(item: GradeItem) -> dict:
    return {"item_id": str(item.item_id), "course_id": str(item.course_id), "kind": item.kind, "title": item.title,
            "instructions": item.instructions, "due_at": item.due_at, "max_score": float(item.max_score),
            "published_at": item.published_at}


def add_item(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, values: dict) -> GradeItem:
    my_course(db, professor_id, course_id)
    item = GradeItem(item_id=uuid.uuid4(), course_id=course_id, **values)
    db.add(item)
    audit(db, "GRADE_ITEM_CREATED", professor_id, "grade_item", item.item_id)
    db.commit()
    return item


def change_item(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, values: dict) -> GradeItem:
    item = my_item(db, professor_id, item_id, lock=True)
    if "max_score" in values:
        highest = db.scalar(select(func.max(Grade.score)).where(Grade.item_id == item_id))
        if highest is not None and highest > values["max_score"]:
            raise Refused(f"A student already has {highest.normalize():f} points. The maximum cannot be lower.")
    for name, value in values.items():
        setattr(item, name, value)
    db.commit()
    return item


def delete_item(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, with_grades: bool) -> None:
    item = my_item(db, professor_id, item_id, lock=True)
    files = list(db.scalars(select(Submission).where(Submission.item_id == item_id)))
    grades = db.scalar(select(func.count()).select_from(Grade).where(Grade.item_id == item_id))
    if (files or grades) and not with_grades:
        raise Refused(f"This has {grades} grades and {len(files)} files from students")
    audit(db, "GRADE_ITEM_DELETED", professor_id, "grade_item", item_id, {"grades": grades, "files": len(files)})
    db.delete(item)
    db.commit()
    for submission in files:
        _delete_file(submission.storage_uri)


def _delete_file(storage_uri: str) -> None:
    try:
        (file_path(Submission(storage_uri=storage_uri))).unlink(missing_ok=True)
    except OSError as error:  # nobody can reach it any more; somebody has to clean it up by hand
        logger.error("A deleted student file is still on disk: %s", type(error).__name__)


# ---------- professor: grades ----------

def gradebook(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID) -> dict:
    people = participants.all_of(db, professor_id, course_id)
    items = items_of(db, course_id)
    ids = [i.item_id for i in items]
    grades: dict[uuid.UUID, dict] = {}
    for g in db.scalars(select(Grade).where(Grade.item_id.in_(ids))):
        grades.setdefault(g.participant_id, {})[str(g.item_id)] = {"score": float(g.score), "feedback": g.feedback}
    handed_in: dict[uuid.UUID, dict] = {}
    due = {i.item_id: i.due_at for i in items}
    for s in db.scalars(select(Submission).where(Submission.item_id.in_(ids))):
        handed_in.setdefault(s.student_id, {})[str(s.item_id)] = submission_view(s, due[s.item_id])
    return {"items": [item_view(i) for i in items],
            "participants": [{**participants.view(p), "grades": grades.get(p.participant_id, {}),
                              "submissions": handed_in.get(p.student_id, {})} for p in people]}


def _score(value, best: Decimal) -> Decimal:
    """Raises ValueError with a text for the professor."""
    text = str(value).strip()
    if text.count(",") == 1 and "." not in text:
        text = text.replace(",", ".")  # 8,5
    try:
        score = Decimal(text)
    except InvalidOperation:
        raise ValueError(f'"{text[:20]}" is not a number') from None
    if not score.is_finite() or score < 0 or score > best:
        raise ValueError(f"The grade must be from 0 to {best.normalize():f}")
    return round(score, 2)


def _save(db: Session, item: GradeItem, participant_id: uuid.UUID, score: Decimal | None, feedback: str | None) -> None:
    grade = db.get(Grade, (item.item_id, participant_id))
    if score is None:
        if grade:
            db.delete(grade)
    elif grade is None:
        db.add(Grade(item_id=item.item_id, participant_id=participant_id, score=score, feedback=feedback or ""))
    else:
        grade.score, grade.updated_at = score, now()
        if feedback is not None:  # a file without a feedback column keeps the old feedback
            grade.feedback = feedback


def save_grades(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, entries: list) -> None:
    """All or nothing. An entry without a score removes the grade."""
    item = my_item(db, professor_id, item_id, lock=True)
    people = {p.participant_id: p for p in participants.active(db, item.course_id)}
    for entry in entries:
        if entry.participant_id not in people:
            raise Refused("Unknown student", 404)
        try:
            score = None if entry.score is None else _score(entry.score, item.max_score)
        except ValueError as problem:
            raise Refused(f"{people[entry.participant_id].name}: {problem}", 422) from None
        _save(db, item, entry.participant_id, score, entry.feedback)
    audit(db, "GRADES_SAVED", professor_id, "grade_item", item_id, {"count": len(entries)})
    db.commit()


def import_grades(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, file: UploadFile) -> dict:
    """Saves the good rows and says what is wrong with the others. An empty grade changes nothing."""
    item = my_item(db, professor_id, item_id, lock=True)
    rows = sheets.read(file, item.title)
    if not any(r.cells.get("grade") for r in rows):
        raise Refused(f'The list needs a column named "Grade" or "{item.title}"', 422)
    if not any(r.cells.get("number") or r.cells.get("email") for r in rows):
        raise Refused("The list needs a column for the student ID or the email", 422)
    people = participants.active(db, item.course_id)
    by_number = {p.student_number.lower(): p for p in people}
    by_email = {p.email: p for p in people}
    saved, empty, errors, seen = 0, 0, [], set()
    for row in rows:
        number, email = row.cells.get("number", ""), row.cells.get("email", "").lower()
        p = by_number.get(number.lower()) if number else by_email.get(email)
        value, problem = row.cells.get("grade", ""), None
        if value in ("", "-"):
            empty += 1
            continue
        if p is None:
            problem = "This student is not in the course"
        elif email and number and p.email != email:
            problem = "The student ID and the email belong to different students"
        elif p.participant_id in seen:
            problem = "This student is in the list twice"
        else:
            try:
                score = _score(value, item.max_score)
            except ValueError as wrong:
                problem = str(wrong)
        if problem:
            errors.append({"line": row.line, "student": number or email or row.cells.get("name", ""),
                           "problem": problem})
            continue
        seen.add(p.participant_id)
        _save(db, item, p.participant_id, score, row.cells.get("feedback"))
        saved += 1
    audit(db, "GRADES_SAVED", professor_id, "grade_item", item_id, {"count": saved, "refused": len(errors)})
    db.commit()
    return {"saved": saved, "empty": empty, "errors": errors}


def publish(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, visible: bool) -> GradeItem:
    item = my_item(db, professor_id, item_id, lock=True)
    if visible and not db.scalar(select(func.count()).select_from(Grade).where(Grade.item_id == item_id)):
        raise Refused("There are no grades to publish yet")
    item.published_at = (item.published_at or now()) if visible else None
    audit(db, "GRADES_PUBLISHED" if visible else "GRADES_HIDDEN", professor_id, "grade_item", item_id)
    db.commit()
    return item


# ---------- handed-in work ----------

def submission_view(s: Submission, due_at: datetime | None) -> dict:
    return {"submission_id": str(s.submission_id), "file_name": s.file_name, "size_bytes": s.size_bytes,
            "submitted_at": s.submitted_at, "late": due_at is not None and s.submitted_at > due_at}


def hand_in(db: Session, student_id: uuid.UUID, item_id: uuid.UUID, file: UploadFile) -> dict:
    item = db.get(GradeItem, item_id, with_for_update=True)
    if item is None or item.kind != ItemKind.ASSIGNMENT.value or not student.enrolled(db, student_id, item.course_id):
        raise Refused("Unknown assignment", 404)
    if item.published_at:
        raise Refused("The grades are out, so this assignment is closed")
    stored = lectures.store(file, None, None)  # the same checks as for a lecture file
    submission = db.scalar(select(Submission).where(Submission.item_id == item_id,
                                                    Submission.student_id == student_id))
    old = submission.storage_uri if submission else None
    if submission is None:
        submission = Submission(submission_id=uuid.uuid4(), item_id=item_id, student_id=student_id)
        db.add(submission)
    submission.file_name, submission.media_type = stored.file_name, stored.media_type
    submission.size_bytes, submission.storage_uri = stored.size_bytes, stored.storage_uri
    submission.submitted_at = now()
    try:
        db.commit()
    except Exception:
        _delete_file(stored.storage_uri)
        raise
    if old:
        _delete_file(old)
    return submission_view(submission, item.due_at)


def open_submission(db: Session, submission_id: uuid.UUID, *, professor_id: uuid.UUID | None = None,
                    student_id: uuid.UUID | None = None) -> Submission:
    """For the professors of the course, or for the student who handed it in."""
    submission = db.get(Submission, submission_id)
    if submission is None or (student_id is not None and submission.student_id != student_id):
        raise Refused("Unknown file", 404)
    if student_id is None:
        my_item(db, professor_id, submission.item_id)
    return submission


# ---------- announcements ----------

def announcements(db: Session, course_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(Announcement, User.name).join(User, User.user_id == Announcement.posted_by)
                      .where(Announcement.course_id == course_id).order_by(Announcement.posted_at.desc()))
    return [{"announcement_id": str(a.announcement_id), "title": a.title, "text": a.text, "posted_at": a.posted_at,
             "posted_by": name} for a, name in rows]


def announce(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, title: str, text: str) -> None:
    my_course(db, professor_id, course_id)
    db.add(Announcement(course_id=course_id, posted_by=professor_id, title=title, text=text))
    audit(db, "ANNOUNCEMENT_POSTED", professor_id, "course", course_id)
    db.commit()


def delete_announcement(db: Session, professor_id: uuid.UUID, announcement_id: uuid.UUID) -> None:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise Refused("Unknown announcement", 404)
    my_course(db, professor_id, announcement.course_id)
    db.delete(announcement)
    db.commit()


# ---------- student ----------

def _for_student(db: Session, student_id: uuid.UUID, items: list[GradeItem]) -> list[dict]:
    ids = [i.item_id for i in items]
    files = {s.item_id: s for s in db.scalars(select(Submission).where(Submission.item_id.in_(ids),
                                                                       Submission.student_id == student_id))}
    grades = {g.item_id: g for g in db.scalars(
        select(Grade).join(Participant, Participant.participant_id == Grade.participant_id)
        .join(GradeItem, GradeItem.item_id == Grade.item_id)
        .where(Grade.item_id.in_(ids), Participant.student_id == student_id, Participant.removed_at.is_(None),
               GradeItem.published_at.is_not(None)))}
    result = []
    for item in items:
        file, grade = files.get(item.item_id), grades.get(item.item_id)
        result.append({**item_view(item), "submission": submission_view(file, item.due_at) if file else None,
                       "grade": {"score": float(grade.score), "feedback": grade.feedback} if grade else None})
    return result


def student_course(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> dict:
    if not student.enrolled(db, student_id, course_id):
        raise Refused("Unknown course", 404)
    professors = db.scalars(select(User.name).join(CourseAssignment, CourseAssignment.professor_id == User.user_id)
                            .where(CourseAssignment.course_id == course_id).order_by(User.name))
    return {"professors": list(professors), "announcements": announcements(db, course_id),
            "items": _for_student(db, student_id, items_of(db, course_id)),
            "classmates": [p.name for p in participants.active(db, course_id)]}


def deadlines(db: Session, student_id: uuid.UUID) -> list[dict]:
    """The next exams and assignments of all courses, the nearest first."""
    courses: dict[uuid.UUID, Course] = {c.course_id: c for c in student.my_courses(db, student_id)}
    items = list(db.scalars(select(GradeItem).where(GradeItem.course_id.in_(courses), GradeItem.due_at >= now())
                            .order_by(GradeItem.due_at).limit(10)))
    return [{**i, "course_code": courses[uuid.UUID(i["course_id"])].code} for i in _for_student(db, student_id, items)]
