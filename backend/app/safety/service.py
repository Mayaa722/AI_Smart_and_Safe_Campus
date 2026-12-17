"""Actions by Security and Clinic, plus the review-time escalation job.

Each action checks SM-S01 (states.move), writes the audit log, commits,
and only then sends live updates.
"""
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.models import Role, User
from app.core.service import audit, now
from app.database import SessionLocal
from app.safety import alert_texts, live, states
from app.safety.detections import summary
from app.safety.models import (ActionType, Alert, AlertDelivery, DeliveryStatus, EventType, Incident,
                               IncidentStatus as S, IN_REVIEW_STATUSES, MedicalRequest, MedicalStatus,
                               Priority, REVIEWED_STATUSES, Severity)


class ActionRefused(Exception):
    """A rule other than SM-S01 refused the action (for example a missing field)."""


class NotAllowedNow(Exception):
    """The action is not possible in the incident's current state."""


def _changed(incident: Incident, event: str = "INCIDENT_CHANGED") -> None:
    live.publish(live.to_security(event, summary(incident)))


def medical_summary(request: MedicalRequest) -> dict:
    """What the Clinic sees: no confidence, no evidence image."""
    return {
        "request_id": str(request.request_id), "incident_id": str(request.incident_id),
        "incident_type": request.incident_type, "location": request.location, "status": request.status,
        "clinical_outcome": request.clinical_outcome, "fastest_route": request.fastest_route,
        "requested_by": str(request.requested_by),
        "handled_by": str(request.handled_by) if request.handled_by else None,
        "created_at": request.created_at,
    }


# ---------- review ----------

def set_severity(db: Session, incident: Incident, severity: Severity, user_id: uuid.UUID) -> None:
    if S(incident.status) not in IN_REVIEW_STATUSES:
        raise ActionRefused("Severity can only be changed while the incident is being reviewed")
    old = incident.severity
    incident.severity = severity.value
    audit(db, "INCIDENT_SEVERITY_CHANGED", user_id, "incident", incident.incident_id,
          {"from": old, "to": severity.value})
    db.commit()
    _changed(incident)


def footage_review(db: Session, incident: Incident, user_id: uuid.UUID, start: bool) -> None:
    states.move(db, incident, S.FOOTAGE_REVIEW if start else S.PENDING_REVIEW, user_id)
    db.commit()
    _changed(incident)


def dismiss(db: Session, incident: Incident, user_id: uuid.UUID, reason: str) -> None:
    if not reason.strip():
        raise ActionRefused("A dismissal reason is required")
    states.move(db, incident, S.DISMISSED, user_id)
    current = now()
    incident.dismissal_reason = reason.strip()
    incident.reviewed_by, incident.reviewed_at, incident.closed_at = user_id, current, current
    db.commit()
    _changed(incident)


def _send_alert(db: Session, incident: Incident, user_id: uuid.UUID, action_type: ActionType,
                instructions: str) -> tuple[Alert, int]:
    """Adds an alert and one delivery row per active student and professor. The caller commits."""
    if not instructions.strip():
        raise ActionRefused("Alert instructions are required")
    alert = Alert(alert_id=uuid.uuid4(), incident_id=incident.incident_id, sent_by=user_id,
                  action_type=action_type.value, instructions=instructions.strip(), sent_at=now())
    db.add(alert)
    db.flush()
    recipients = db.scalars(select(User.user_id).where(
        User.active.is_(True), User.role.in_([Role.STUDENT.value, Role.PROFESSOR.value]))).all()
    db.add_all(AlertDelivery(alert_id=alert.alert_id, user_id=r) for r in recipients)
    return alert, len(recipients)


def confirm(db: Session, incident: Incident, user_id: uuid.UUID, action_type: ActionType,
            instructions: str, severity: Severity | None = None) -> Alert:
    """Confirms the incident AND sends the campus alert to every active student and
    professor, in one transaction: a confirmed incident without an alert cannot exist."""
    if not instructions.strip():
        raise ActionRefused("Alert instructions are required")
    states.move(db, incident, S.CONFIRMED, user_id)
    if severity is not None:
        incident.severity = severity.value
    incident.reviewed_by, incident.reviewed_at = user_id, now()
    alert, recipients = _send_alert(db, incident, user_id, action_type, instructions)
    audit(db, "ALERT_SENT", user_id, "alert", alert.alert_id,
          {"incident_id": str(incident.incident_id), "action_type": action_type.value, "recipients": recipients})
    db.commit()
    _changed(incident)
    live.publish(live.push_pending())
    return alert


def send_updated_alert(db: Session, incident: Incident, user_id: uuid.UUID, action_type: ActionType,
                       instructions: str) -> Alert:
    """A new alert for an incident that is already confirmed (for example smoke that became
    fire). The incident state does not change; the previous alert is marked as replaced."""
    if S(incident.status) not in REVIEWED_STATUSES:
        raise NotAllowedNow("An updated alert can only be sent after the incident is confirmed and before it is closed")
    previous = db.scalar(select(Alert).where(Alert.incident_id == incident.incident_id,
                                             Alert.replaced_by_alert_id.is_(None)).with_for_update())
    alert, recipients = _send_alert(db, incident, user_id, action_type, instructions)
    if previous is not None:
        previous.replaced_by_alert_id = alert.alert_id
    audit(db, "ALERT_UPDATED", user_id, "alert", alert.alert_id,
          {"incident_id": str(incident.incident_id), "action_type": action_type.value, "recipients": recipients,
           "replaces": str(previous.alert_id) if previous else None})
    db.commit()
    live.publish(live.push_pending())
    return alert


# ---------- response ----------

def request_medical(db: Session, incident: Incident, user_id: uuid.UUID, location: str | None) -> MedicalRequest:
    states.move(db, incident, S.MEDICAL_RESPONSE, user_id)
    request = MedicalRequest(request_id=uuid.uuid4(), incident_id=incident.incident_id, requested_by=user_id,
                             location=(location or incident.location).strip(), incident_type=incident.event_type,
                             status=MedicalStatus.PENDING.value)
    db.add(request)
    audit(db, "MEDICAL_REQUEST_CREATED", user_id, "medical_request", request.request_id,
          {"incident_id": str(incident.incident_id)})
    db.commit()
    db.refresh(request)
    _changed(incident)
    live.publish(live.to_security_and_clinic("MEDICAL_REQUEST_NEW", medical_summary(request)))
    return request


def start_response(db: Session, incident: Incident, user_id: uuid.UUID) -> None:
    states.move(db, incident, S.RESPONDING, user_id, {"medical_needed": False})
    db.commit()
    _changed(incident)


def update_medical(db: Session, request: MedicalRequest, user_id: uuid.UUID, target: MedicalStatus,
                   clinical_outcome: str | None) -> None:
    current = MedicalStatus(request.status)
    if states.MEDICAL_NEXT.get(current) != target:
        raise states.InvalidTransition(current.value, target.value)
    if target == MedicalStatus.HANDLED and not (clinical_outcome or "").strip():
        raise ActionRefused("A clinical outcome is required to mark the request handled")
    request.status = target.value
    if target == MedicalStatus.ACKNOWLEDGED:
        request.handled_by = user_id
    audit(db, "MEDICAL_REQUEST_STATUS_CHANGED", user_id, "medical_request", request.request_id,
          {"from": current.value, "to": target.value})
    incident = request.incident
    if target == MedicalStatus.HANDLED:
        request.clinical_outcome = clinical_outcome.strip()
        states.move(db, incident, S.RESPONDING, user_id, {"medical_needed": True})
    db.commit()
    live.publish(live.to_security_and_clinic("MEDICAL_REQUEST_CHANGED", medical_summary(request)))
    if target == MedicalStatus.HANDLED:
        _changed(incident)


def close(db: Session, incident: Incident, user_id: uuid.UUID, final_outcome: str) -> None:
    if not final_outcome.strip():
        raise ActionRefused("A final outcome is required to close the incident")
    states.move(db, incident, S.CLOSED, user_id)
    incident.final_outcome = final_outcome.strip()
    incident.closed_at = now()
    db.commit()
    _changed(incident)
    recipients = db.scalars(select(AlertDelivery.user_id).join(Alert).where(
        Alert.incident_id == incident.incident_id).distinct()).all()
    live.publish(live.all_clear(list(recipients), {
        "incident_id": str(incident.incident_id), "location": incident.location,
        "message": alert_texts.all_clear(incident.location), "closed_at": incident.closed_at}))


# ---------- campus side ----------

def acknowledge(db: Session, alert_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    delivery = db.get(AlertDelivery, (alert_id, user_id))
    if delivery is None:
        return False
    if not delivery.acknowledged:
        delivery.acknowledged, delivery.acknowledged_at = True, now()
        delivery.delivery_status = DeliveryStatus.DELIVERED.value
        db.commit()
    return True


# ---------- background job ----------

def escalate_overdue() -> list[dict]:
    """Incidents waiting for review longer than REVIEW_TIMEOUT_SECONDS become URGENT."""
    limit = now() - timedelta(seconds=settings.review_timeout_seconds)
    with SessionLocal() as db:
        overdue = db.scalars(select(Incident).where(
            Incident.status.in_([S.PENDING_REVIEW.value, S.FOOTAGE_REVIEW.value]),
            Incident.priority == Priority.NORMAL.value, Incident.detected_at <= limit).with_for_update()).all()
        for incident in overdue:
            incident.priority = Priority.URGENT.value
            incident.escalated_at = now()
            audit(db, "INCIDENT_ESCALATED", entity_type="incident", entity_id=incident.incident_id,
                  details={"reason": "not_reviewed_in_time"})
        db.commit()
        return [summary(i) for i in overdue]


def alert_draft(incident: Incident, action_type: ActionType | None) -> dict:
    action, text = alert_texts.draft(EventType(incident.event_type), incident.location, action_type)
    return {"action_type": action.value, "instructions": text}

