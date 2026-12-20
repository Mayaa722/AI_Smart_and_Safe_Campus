"""The student list of a course.

A professor adds students by hand or from a file. A student without an account waits in the list ("pending") and can
already get grades. The line is connected to an account only when both the student number and the email are the
same: a typing mistake must never show one student's grades to another.
"""
import re
import uuid

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.models import Student, User
from app.core.service import audit, normalize_email, now
from app.education import sheets
from app.education.lectures import Refused, my_course
from app.education.models import Enrollment, EnrollmentStatus, Participant

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def view(p: Participant) -> dict:
    return {"participant_id": str(p.participant_id), "student_number": p.student_number, "name": p.name,
            "email": p.email, "pending": p.student_id is None}


def active(db: Session, course_id: uuid.UUID) -> list[Participant]:
    return list(db.scalars(select(Participant).where(
        Participant.course_id == course_id, Participant.removed_at.is_(None)).order_by(Participant.name)))


def link(db: Session, *where) -> None:
    """Connects waiting lines with the accounts that exist now, and opens the course for those students."""
    rows = db.execute(select(Participant, Student.user_id)
                      .join(Student, func.lower(Student.student_id) == func.lower(Participant.student_number))
                      .join(User, (User.user_id == Student.user_id) & (User.email == Participant.email))
                      .where(Participant.student_id.is_(None), Participant.removed_at.is_(None), *where)).all()
    for participant, user_id in rows:
        participant.student_id = user_id
        _enroll(db, participant)
    if rows:
        db.commit()


def _enroll(db: Session, p: Participant) -> None:
    enrollment = db.scalar(select(Enrollment).where(Enrollment.course_id == p.course_id,
                                                    Enrollment.student_id == p.student_id))
    if enrollment is None:
        db.add(Enrollment(course_id=p.course_id, student_id=p.student_id))
    else:
        enrollment.status = EnrollmentStatus.ACTIVE.value


def _add_enrolled(db: Session, course_id: uuid.UUID) -> None:
    """Students who were enrolled by a script, not through a list, get their line too."""
    listed = select(Participant.student_id).where(Participant.course_id == course_id,
                                                  Participant.student_id.is_not(None))
    rows = db.execute(select(Student, User).join(User, User.user_id == Student.user_id)
                      .join(Enrollment, Enrollment.student_id == Student.user_id)
                      .where(Enrollment.course_id == course_id, Enrollment.status == EnrollmentStatus.ACTIVE.value,
                             Student.user_id.not_in(listed))).all()
    for student, user in rows:
        same = db.scalars(select(Participant).where(Participant.course_id == course_id, or_(
            Participant.student_number == student.student_id, Participant.email == user.email))).all()
        if not same:
            db.add(Participant(course_id=course_id, student_id=user.user_id, student_number=student.student_id,
                               name=user.name, email=user.email))
    if rows:
        db.commit()


def all_of(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID) -> list[Participant]:
    my_course(db, professor_id, course_id)
    _add_enrolled(db, course_id)
    link(db, Participant.course_id == course_id)
    return active(db, course_id)


def mine(db: Session, professor_id: uuid.UUID, participant_id: uuid.UUID) -> Participant:
    participant = db.get(Participant, participant_id)
    if participant is None:
        raise Refused("Unknown student", 404)
    my_course(db, professor_id, participant.course_id)
    return participant


def import_file(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, file: UploadFile) -> dict:
    my_course(db, professor_id, course_id)
    rows = sheets.read(file)
    missing = [label for key, label in (("number", "Student ID"), ("name", "Name"), ("email", "Email"))
               if not any(r.cells.get(key) for r in rows)]
    if missing:
        raise Refused(f"The list needs a column for: {', '.join(missing)}", 422)
    return add(db, professor_id, course_id, rows)


def add(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, rows: list[sheets.Row]) -> dict:
    """Saves the good rows and says what is wrong with the others."""
    all_of(db, professor_id, course_id)
    known = list(db.scalars(select(Participant).where(Participant.course_id == course_id)))
    by_number = {p.student_number.lower(): p for p in known}
    by_email = {p.email: p for p in known if p.removed_at is None}
    added, updated, errors, seen = 0, 0, [], set()
    for row in rows:
        number, name = row.cells.get("number", ""), row.cells.get("name", "")
        email = normalize_email(row.cells.get("email", ""))
        p = by_number.get(number.lower())
        problem = None
        if not number or not name or not email:
            problem = "Student ID, name and email are all needed"
        elif len(number) > 40 or len(name) > 120 or len(email) > 254:
            problem = "A value is too long"
        elif not EMAIL.fullmatch(email):
            problem = "This is not an email address"
        elif number.lower() in seen:
            problem = "This student ID is in the list twice"
        elif by_email.get(email) not in (None, p) or (p and p.student_id and by_email.get(p.email) not in (None, p)):
            problem = "Another student in this course has this email"
        if problem:
            errors.append({"line": row.line, "student": number or name or email, "problem": problem})
            continue
        seen.add(number.lower())
        if p is None:
            p = Participant(participant_id=uuid.uuid4(), course_id=course_id, student_number=number, name=name,
                            email=email)
            db.add(p)
            by_number[number.lower()] = by_email[email] = p
            added += 1
            continue
        back = p.removed_at is not None
        p.removed_at = None
        if p.student_id is None:  # a connected line keeps the data of the account
            changed = (p.name, p.email) != (name, email)
            by_email.pop(p.email, None)
            p.name, p.email = name, email
            by_email[email] = p
        else:
            changed = False
            if back:
                _enroll(db, p)
        added += back
        updated += changed and not back
    audit(db, "PARTICIPANTS_ADDED", professor_id, "course", course_id,
          {"added": added, "updated": updated, "refused": len(errors)})
    db.commit()
    link(db, Participant.course_id == course_id)
    return {"added": added, "updated": updated, "unchanged": len(rows) - added - updated - len(errors),
            "errors": errors}


def remove(db: Session, professor_id: uuid.UUID, participant_id: uuid.UUID) -> None:
    """The student loses access to the course. Their grades stay, and come back when they are added again."""
    participant = mine(db, professor_id, participant_id)
    participant.removed_at = now()
    if participant.student_id:
        enrollment = db.scalar(select(Enrollment).where(Enrollment.course_id == participant.course_id,
                                                        Enrollment.student_id == participant.student_id))
        if enrollment:
            enrollment.status = EnrollmentStatus.DROPPED.value
    audit(db, "PARTICIPANT_REMOVED", professor_id, "course", participant.course_id)
    db.commit()
