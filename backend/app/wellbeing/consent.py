"""The student's five consent switches, all off by default, and the mood and stress check-ins.

Consent controls saving and sharing. It never controls the risk check or the help reply.
"""
import uuid

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.models import Student
from app.core.service import audit, now
from app.wellbeing.models import AlertStatus, CheckIn, ConsentRecord, WellbeingAlert

# switch in the app -> column. "analysis", "trends" and "academic" are stored but do nothing yet (GRAD II).
SWITCHES = {"analysis": "analysis_allowed", "trends": "tracking_allowed", "chat": "chat_history_allowed",
            "therapist": "therapist_access_allowed", "academic": "academic_sharing_allowed"}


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
    row = CheckIn(check_in_id=uuid.uuid4(), student_id=student_id, mood=mood, stress=stress, submitted_at=now())
    db.add(row)
    db.commit()
    return row


def check_ins(db: Session, student_id: uuid.UUID, limit: int) -> list[CheckIn]:
    return list(db.scalars(select(CheckIn).where(CheckIn.student_id == student_id)
                           .order_by(CheckIn.submitted_at.desc()).limit(limit)))


def delete_check_in(db: Session, student_id: uuid.UUID, check_in_id: uuid.UUID) -> None:
    found = db.execute(delete(CheckIn).where(CheckIn.check_in_id == check_in_id, CheckIn.student_id == student_id))
    if not found.rowcount:
        raise Refused("Unknown check-in", 404)
    db.commit()


def delete_check_ins(db: Session, student_id: uuid.UUID) -> int:
    count = db.execute(delete(CheckIn).where(CheckIn.student_id == student_id)).rowcount
    db.commit()
    return count
