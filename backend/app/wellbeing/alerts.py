"""Crisis alerts. Only therapists see them, and only while the student's therapist switch is on.

- A therapist sees who, the type, the level, the time and a fixed summary. Never chat text, journals or check-ins.
- Consent is checked again on every request, so access stops at the moment the student withdraws it.
- Professors, other students, Security and Clinic are never told.
- The audit log says which therapist opened which alert, but not what it is about or who the student is.
"""
import logging
import uuid
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.models import Role, Student, User, Website
from app.core.service import audit, now
from app.database import SessionLocal
from app.safety import live
from app.wellbeing import consent
from app.wellbeing.consent import Refused
from app.wellbeing.models import AlertStatus, AlertType, DecisionType, RiskLabel, TherapistDecision
from app.wellbeing.models import WellbeingAlert as Alert

logger = logging.getLogger(__name__)
SUMMARIES = {
    RiskLabel.SELF_HARM: "The well-being chat flagged possible self-harm. The student was shown the help options. "
                         "This is an automatic check, not a diagnosis, and it can be wrong.",
    RiskLabel.THREATS_TO_OTHERS: "The well-being chat flagged a possible threat to others. The student was shown the "
                                 "help options. This is an automatic check, not a diagnosis, and it can be wrong.",
}


# ---------- from the chat ----------

def raise_crisis(student_id: uuid.UUID, label: RiskLabel) -> bool:
    """True when a therapist is told. Never raises: the student must get the help reply in any case."""
    for _ in range(2):  # tried twice, so one short database problem does not lose an alert
        try:
            with SessionLocal() as db:
                return _raise_crisis(db, student_id, label)
        except Exception as error:
            logger.error("A well-being notice could not be saved: %s", type(error).__name__)
    return False


def _raise_crisis(db: Session, student_id: uuid.UUID, label: RiskLabel) -> bool:
    db.get(Student, student_id, with_for_update=True)  # waits for a consent change or another message
    if settings.crisis_alert_requires_consent and not consent.current(db, student_id)["therapist"]:
        return False
    # Without any therapist the alert is kept for later, but the student must not read that somebody was alerted.
    told = db.scalar(select(User.user_id).where(User.role == Role.THERAPIST.value, User.active).limit(1)) is not None
    since = now() - timedelta(minutes=settings.crisis_alert_repeat_minutes)
    unread = db.scalars(select(Alert).where(
        Alert.student_id == student_id, Alert.alert_type == AlertType.CRISIS.value,
        Alert.status == AlertStatus.OPEN.value, Alert.created_at > since))
    if any(a.summary_encrypted == SUMMARIES[label] for a in unread):
        return told
    alert_id = uuid.uuid4()
    db.add(Alert(alert_id=alert_id, student_id=student_id, alert_type=AlertType.CRISIS.value, risk_level=3,
                 summary_encrypted=SUMMARIES[label], status=AlertStatus.OPEN.value, created_at=now()))
    db.commit()
    live.publish(live.manager.send_to_roles(Website.CAMPUS, {Role.THERAPIST},
                                            {"type": "WELLBEING_ALERT", "data": {"alert_id": str(alert_id)}}))
    return told


# ---------- therapist ----------

def _readable(query):
    """Only alerts a therapist may see at this moment."""
    latest = consent.newest().subquery()
    rule = Alert.student_id.in_(select(latest.c.student_id).where(latest.c.therapist_access_allowed))
    if not settings.crisis_alert_requires_consent:
        rule = or_(rule, Alert.alert_type == AlertType.CRISIS.value)
    return query.where(rule)


def listed(db: Session, therapist_id: uuid.UUID, status: AlertStatus | None) -> list[dict]:
    """Newest first. Students without consent are left out and not mentioned."""
    query = _readable(select(Alert))
    if status:
        query = query.where(Alert.status == status.value)
    rows = list(db.scalars(query.order_by(Alert.created_at.desc())))
    views = [view(db, alert, therapist_id) for alert in rows]
    if rows:
        audit(db, "WELLBEING_ALERTS_LISTED", therapist_id, details={"alert_ids": [str(a.alert_id) for a in rows]})
        db.commit()
    return views


def _find(db: Session, alert_id: uuid.UUID, lock: bool = False) -> Alert:
    alert = db.get(Alert, alert_id, with_for_update=lock)
    if alert is None:
        raise Refused("Unknown alert", 404)
    if db.scalar(_readable(select(Alert.alert_id)).where(Alert.alert_id == alert_id)) is None:
        raise Refused("The student does not share this with the therapist.", 403)
    return alert


def opened(db: Session, therapist_id: uuid.UUID, alert_id: uuid.UUID) -> dict:
    result = view(db, _find(db, alert_id), therapist_id)
    audit(db, "WELLBEING_ALERT_OPENED", therapist_id, "wellbeing_alert", alert_id)
    db.commit()
    return result


def take(db: Session, therapist_id: uuid.UUID, alert_id: uuid.UUID) -> dict:
    """OPEN -> IN_REVIEW. Another therapist can take it over while it is not closed."""
    alert = _find(db, alert_id, lock=True)
    if alert.status == AlertStatus.CLOSED.value:
        raise Refused("This alert is closed")
    alert.status, alert.therapist_id = AlertStatus.IN_REVIEW.value, therapist_id
    audit(db, "WELLBEING_ALERT_TAKEN", therapist_id, "wellbeing_alert", alert_id)
    db.commit()
    return view(db, alert, therapist_id)


def decide(db: Session, therapist_id: uuid.UUID, alert_id: uuid.UUID, kind: DecisionType, note: str | None) -> dict:
    """IN_REVIEW -> CLOSED, only with a decision of the therapist who took the alert."""
    alert = _find(db, alert_id, lock=True)
    if alert.status != AlertStatus.IN_REVIEW.value or alert.therapist_id != therapist_id:
        raise Refused("Take this alert first")
    db.add(TherapistDecision(alert_id=alert_id, therapist_id=therapist_id, type=kind.value, note_encrypted=note,
                             decided_at=now()))
    alert.status = AlertStatus.CLOSED.value
    audit(db, "WELLBEING_ALERT_DECIDED", therapist_id, "wellbeing_alert", alert_id)
    db.commit()
    return view(db, alert, therapist_id)


def view(db: Session, alert: Alert, therapist_id: uuid.UUID) -> dict:
    student = db.get(Student, alert.student_id)
    decision = db.scalar(select(TherapistDecision).where(TherapistDecision.alert_id == alert.alert_id))
    closed = alert.status == AlertStatus.CLOSED.value
    return {"alert_id": str(alert.alert_id), "alert_type": alert.alert_type, "risk_level": alert.risk_level,
            "summary": alert.summary_encrypted, "status": alert.status, "created_at": alert.created_at,
            "student": {"name": student.user.name, "student_id": student.student_id},
            "taken": alert.therapist_id is not None, "taken_by_me": alert.therapist_id == therapist_id,
            "closed_because": None if not closed else "DECISION" if decision else "ACCESS_WITHDRAWN",
            "decision": {"type": decision.type, "note": decision.note_encrypted, "decided_at": decision.decided_at}
            if decision else None}
