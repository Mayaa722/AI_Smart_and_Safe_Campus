"""SM-S01: the incident lifecycle. Every allowed move is listed here; any other move is refused.

    DETECTED         -> LOGGED (final)       low confidence AND low severity
    DETECTED         -> PENDING_REVIEW       everything else
    PENDING_REVIEW   -> FOOTAGE_REVIEW       Security asks for footage
    FOOTAGE_REVIEW   -> PENDING_REVIEW       Security finished reviewing footage
    PENDING_REVIEW   -> DISMISSED (final)    false alarm, reason required
    PENDING_REVIEW   -> CONFIRMED            Security confirms; campus alert sent in the same action
    CONFIRMED        -> MEDICAL_RESPONSE     medical help needed; request goes to Clinic
    CONFIRMED        -> RESPONDING           no medical need
    MEDICAL_RESPONSE -> RESPONDING           Clinic marks the request HANDLED with an outcome
    RESPONDING       -> CLOSED (final)       Security declares the area safe; final outcome required
"""
import uuid

from sqlalchemy.orm import Session

from app.core.service import audit
from app.safety.models import Incident, IncidentStatus as S, MedicalStatus as M

TRANSITIONS: dict[S, set[S]] = {
    S.DETECTED: {S.LOGGED, S.PENDING_REVIEW},
    S.PENDING_REVIEW: {S.FOOTAGE_REVIEW, S.DISMISSED, S.CONFIRMED},
    S.FOOTAGE_REVIEW: {S.PENDING_REVIEW},
    S.CONFIRMED: {S.MEDICAL_RESPONSE, S.RESPONDING},
    S.MEDICAL_RESPONSE: {S.RESPONDING},
    S.RESPONDING: {S.CLOSED},
}

# Medical requests only move one step forward.
MEDICAL_NEXT: dict[M, M] = {M.PENDING: M.ACKNOWLEDGED, M.ACKNOWLEDGED: M.DISPATCHED, M.DISPATCHED: M.HANDLED}


class InvalidTransition(Exception):
    def __init__(self, current: str, target: str):
        super().__init__(f"An incident cannot move from {current} to {target}")


def can_move(current: S, target: S) -> bool:
    return target in TRANSITIONS.get(current, set())


def move(db: Session, incident: Incident, target: S, performed_by: uuid.UUID | None,
         details: dict | None = None) -> None:
    """Changes the incident's state if SM-S01 allows it, and writes it to the audit log.
    The caller commits."""
    current = S(incident.status)
    if not can_move(current, target):
        raise InvalidTransition(current.value, target.value)
    incident.status = target.value
    audit(db, "INCIDENT_STATUS_CHANGED", performed_by=performed_by, entity_type="incident",
          entity_id=incident.incident_id, details={"from": current.value, "to": target.value, **(details or {})})
