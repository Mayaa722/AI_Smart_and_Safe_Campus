"""The bell in the top bar.

Students: announcements of their courses, newly published texts, a practice quiz that is ready.
Professors: a draft that is ready to review, a file that could not be opened, handed-in work (one line per
assignment, "3 students handed in Assignment 2", not one per student).

Each notification belongs to one user and is only ever sent to that user.
"""
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.service import now
from app.education.models import CourseAssignment, Enrollment, EnrollmentStatus, Notification

SHOWN = 30


def add(db: Session, user_ids, kind: str, title: str, link: dict) -> None:
    """The caller commits."""
    for user_id in set(user_ids):
        db.add(Notification(user_id=user_id, kind=kind, title=title[:300], link=link))


def students_of(db: Session, course_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(Enrollment.student_id).where(
        Enrollment.course_id == course_id, Enrollment.status == EnrollmentStatus.ACTIVE.value)))


def professors_of(db: Session, course_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(CourseAssignment.professor_id).where(CourseAssignment.course_id == course_id)))


def handed_in(db: Session, course_id: uuid.UUID, item_id: uuid.UUID, item_title: str, count: int) -> None:
    """One line per assignment and professor, updated in place and shown as new again. The caller commits."""
    title = f"{count} student{'s' if count != 1 else ''} handed in {item_title}"
    for professor_id in professors_of(db, course_id):
        db.execute(insert(Notification).values(
            notification_id=uuid.uuid4(), user_id=professor_id, kind="HANDED_IN", title=title[:300],
            link={"course_id": str(course_id), "item_id": str(item_id)}, key=f"handed_in:{item_id}", count=count,
            created_at=now()).on_conflict_do_update(
            index_elements=["user_id", "key"], index_where=Notification.key.is_not(None),
            set_={"title": title[:300], "count": count, "created_at": now(), "read_at": None}))


def view(n: Notification) -> dict:
    return {"notification_id": str(n.notification_id), "kind": n.kind, "title": n.title, "link": n.link,
            "created_at": n.created_at, "read": n.read_at is not None}


def mine(db: Session, user_id: uuid.UUID) -> dict:
    rows = db.scalars(select(Notification).where(Notification.user_id == user_id)
                      .order_by(Notification.created_at.desc()).limit(SHOWN))
    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user_id, Notification.read_at.is_(None)))
    return {"unread": unread, "notifications": [view(n) for n in rows]}


def mark_read(db: Session, user_id: uuid.UUID, ids: list[uuid.UUID] | None) -> None:
    """All of the user's notifications, or only the given ones (of that user)."""
    where = [Notification.user_id == user_id, Notification.read_at.is_(None)]
    if ids is not None:
        where.append(Notification.notification_id.in_(ids))
    db.execute(update(Notification).where(*where).values(read_at=now()))
    db.commit()
