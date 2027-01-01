"""The student's consent switches, all off by default, and the mood and stress check-ins (one a day, Cairo time).

Consent controls saving and sharing. It never controls the risk check or the help reply.
"""
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from app.core.models import Student
from app.core.cairo_time import CAIRO_SQL, cairo_day
from app.core.service import audit, now
from app.wellbeing.models import AlertStatus, CheckIn, ConsentRecord, StudentState, WellbeingAlert

# switch in the app -> column. "analysis", "trends" and "academic" are stored but do nothing yet (GRAD II).
SWITCHES = {"analysis": "analysis_allowed", "trends": "tracking_allowed", "chat": "chat_history_allowed",
            "therapist": "therapist_access_allowed", "academic": "academic_sharing_allowed",
            # update spec: used only by Joud. "streak" also needs "trends" to show anything.
            "grades": "grades_allowed", "streak": "streak_shown", "reminder": "reminder_allowed",
            "popups": "popups_allowed"}


class Refused(Exception):
    """A request that is turned down, with a message for the user."""

    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def newest():
    """One row per student: the current permission."""
    return select(ConsentRecord).ext(distinct_on(ConsentRecord.student_id)).order_by(
        ConsentRecord.student_id, ConsentRecord.updated_at.desc())


def current(db: Session, student_id: uuid.UUID) -> dict[str, bool]:
    record = db.scalar(newest().where(ConsentRecord.student_id == student_id))
    return {switch: bool(record and getattr(record, column)) for switch, column in SWITCHES.items()}


def change(db: Session, student_id: uuid.UUID, wanted: dict[str, bool]) -> dict[str, bool]:
    """Saves a new row when something changed. Turning the therapist switch off also closes open alerts."""
    db.get(Student, student_id, with_for_update=True)  # two changes at the same moment wait for each other
    before = current(db, student_id)
    after = {**before, **wanted}
    if after != before:
        db.add(ConsentRecord(student_id=student_id, updated_at=now(),
                             **{column: after[switch] for switch, column in SWITCHES.items()}))
        if before["therapist"] and not after["therapist"]:
            for alert in db.scalars(select(WellbeingAlert).where(WellbeingAlert.student_id == student_id,
                                                                 WellbeingAlert.status != AlertStatus.CLOSED.value)):
                alert.status = AlertStatus.CLOSED.value  # closed without a decision = access withdrawn
        audit(db, "WELLBEING_CONSENT_CHANGED", student_id, "student", student_id,
              {switch: value for switch, value in after.items() if value != before[switch]})
    db.commit()
    return after


# ---------- check-ins: private to the student ----------

def add_check_in(db: Session, student_id: uuid.UUID, mood: int, stress: int) -> CheckIn:
    """One a day in Cairo time. A second one that day changes the first: same id, new mood, stress and time.
    One statement, so two requests at the same moment still leave one row."""
    at = now()
    new = insert(CheckIn).values(check_in_id=uuid.uuid4(), student_id=student_id, mood=mood, stress=stress,
                                 submitted_at=at, day=cairo_day(at))
    check_in_id = db.execute(new.on_conflict_do_update(
        index_elements=[CheckIn.student_id, CheckIn.day],
        set_={"mood": new.excluded.mood, "stress": new.excluded.stress, "submitted_at": new.excluded.submitted_at},
    ).returning(CheckIn.check_in_id)).scalar_one()
    db.commit()
    return db.get(CheckIn, check_in_id, populate_existing=True)


def check_ins(db: Session, student_id: uuid.UUID, limit: int) -> list[CheckIn]:
    """One per day: older extra rows of a day (day = NULL, from before one-a-day) are not shown."""
    return list(db.scalars(select(CheckIn).where(CheckIn.student_id == student_id, CheckIn.day.is_not(None))
                           .order_by(CheckIn.submitted_at.desc()).limit(limit)))


def delete_check_in(db: Session, student_id: uuid.UUID, check_in_id: uuid.UUID) -> None:
    """Deletes the day: every row of this student from the same Cairo day, the hidden older ones too."""
    row = db.scalar(select(CheckIn).where(CheckIn.check_in_id == check_in_id, CheckIn.student_id == student_id))
    if row is None:
        raise Refused("Unknown check-in", 404)
    day = row.day or cairo_day(row.submitted_at)
    db.execute(delete(CheckIn).where(
        CheckIn.student_id == student_id,
        func.date(func.timezone(CAIRO_SQL, CheckIn.submitted_at)) == day))
    db.commit()


def delete_check_ins(db: Session, student_id: uuid.UUID) -> int:
    count = db.execute(delete(CheckIn).where(CheckIn.student_id == student_id)).rowcount
    db.commit()
    return count


# ---------- what Joud already showed or asked ----------

STATE = {"hello": "hello_seen_at", "streak": "streak_asked_at", "reminder": "reminder_asked_at",
         "popups": "popups_asked_at"}


def state(db: Session, student_id: uuid.UUID) -> dict[str, bool]:
    row = db.get(StudentState, student_id)
    return {name: bool(row and getattr(row, column)) for name, column in STATE.items()}


def mark(db: Session, student_id: uuid.UUID, name: str) -> dict[str, bool]:
    """Saves that it was shown or asked. The first time counts; asking again changes nothing."""
    column = STATE[name]
    new = insert(StudentState).values(student_id=student_id, **{column: now()})
    db.execute(new.on_conflict_do_update(
        index_elements=[StudentState.student_id],
        set_={column: func.coalesce(getattr(StudentState, column), new.excluded[column])}))
    db.commit()
    return state(db, student_id)


def delete_state(db: Session, student_id: uuid.UUID) -> None:
    db.execute(delete(StudentState).where(StudentState.student_id == student_id))
