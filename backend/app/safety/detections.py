"""What happens when the Safety AI service reports a detection.

1. Below the model's own threshold                        -> ignored
   Violence with fewer than VIOLENCE_MIN_PERSONS people     -> only the score is logged (audit log)
2. An open incident exists for this source and hazard      -> update it
   (FIRE and SMOKE share one incident; VIOLENCE is separate)
3. The last incident here was dismissed/closed within the cooldown -> ignored
4. Smoke below the low-confidence threshold (LOW severity) -> logged only (LOGGED row)
5. Otherwise                                               -> new incident, sent to Security for review
"""
import uuid
from datetime import timedelta

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.service import audit, now
from app.safety import alert_texts, evidence, live, states
from app.safety.models import (SEVERITY_ORDER, Camera, EventType, Incident, IncidentStatus as S,
                               OPEN_STATUSES, REVIEWED_STATUSES, Priority, Severity, SourceType,
                               VideoUpload, hazard_group)


class DetectionIn(BaseModel):
    source_type: SourceType
    camera_id: uuid.UUID | None = None
    upload_id: uuid.UUID | None = None
    event_type: EventType
    confidence: float = Field(ge=0, le=1)
    image_base64: str | None = None  # best frame (JPEG or PNG)
    video_offset_seconds: float | None = Field(default=None, ge=0)  # uploads: time of that frame
    people_count: int | None = Field(default=None, ge=0)  # VIOLENCE: people seen in the scored window

    @model_validator(mode="after")
    def one_source(self):
        if (self.source_type == SourceType.CAMERA) != (self.camera_id is not None) or \
                (self.source_type == SourceType.UPLOAD) != (self.upload_id is not None):
            raise ValueError("Give camera_id for CAMERA or upload_id for UPLOAD")
        if self.video_offset_seconds is not None and self.source_type != SourceType.UPLOAD:
            raise ValueError("video_offset_seconds is only for uploaded videos")
        if self.event_type == EventType.VIOLENCE and self.people_count is None:
            raise ValueError("VIOLENCE needs people_count")
        return self


class SourceNotFound(Exception):
    pass


def min_confidence(event_type: EventType) -> float:
    return {EventType.FIRE: settings.model_min_confidence_fire,
            EventType.SMOKE: settings.model_min_confidence_smoke,
            EventType.VIOLENCE: settings.violence_threshold - settings.violence_borderline_margin}[event_type]


def default_severity(event_type: EventType, confidence: float = 1.0) -> Severity:
    if is_borderline(event_type.value, confidence):
        return Severity(settings.severity_violence_borderline)
    return Severity({EventType.FIRE: settings.severity_fire,
                     EventType.SMOKE: settings.severity_smoke,
                     EventType.VIOLENCE: settings.severity_violence}[event_type])


def higher(a: str, b: Severity) -> str:
    return max(Severity(a), b, key=SEVERITY_ORDER.index).value


def is_borderline(event_type: str, confidence: float) -> bool:
    """Violence just below its threshold. A stronger detection later removes the mark by itself."""
    return event_type == EventType.VIOLENCE.value and confidence < settings.violence_threshold


def summary(incident: Incident) -> dict:
    """What Security sees about an incident (live and in lists)."""
    return {
        "incident_id": str(incident.incident_id),
        "status": incident.status, "event_type": incident.event_type, "severity": incident.severity,
        "priority": incident.priority, "location": incident.location,
        "confidence_score": incident.confidence_score, "source_type": incident.source_type,
        "review_note": "Borderline, needs review"
        if is_borderline(incident.event_type, incident.confidence_score) else None,
        "camera_id": str(incident.camera_id) if incident.camera_id else None,
        "upload_id": str(incident.upload_id) if incident.upload_id else None,
        "detected_at": incident.detected_at, "last_seen_at": incident.last_seen_at,
        "detection_count": incident.detection_count, "has_evidence": incident.evidence_uri is not None,
        "video_offset_seconds": incident.video_offset_seconds,
        "escalated_at": incident.escalated_at, "reviewed_at": incident.reviewed_at,
        "closed_at": incident.closed_at,
    }


def _source_filter(d: DetectionIn):
    if d.source_type == SourceType.CAMERA:
        return Incident.camera_id == d.camera_id
    return Incident.upload_id == d.upload_id


def _location(db: Session, d: DetectionIn) -> str:
    source = db.get(Camera, d.camera_id) if d.source_type == SourceType.CAMERA else db.get(VideoUpload, d.upload_id)
    if source is None:
        raise SourceNotFound()
    return source.location


def handle_detection(db: Session, d: DetectionIn) -> dict:
    """Returns {"result": ..., "incident_id": ...}."""
    if d.confidence < min_confidence(d.event_type):
        return {"result": "ignored_below_threshold", "incident_id": None}
    location = _location(db, d)
    if d.event_type == EventType.VIOLENCE and d.people_count < settings.violence_min_persons:
        # Checked before anything else, so such a score cannot strengthen an open incident either.
        audit(db, "VIOLENCE_TOO_FEW_PEOPLE", entity_type=d.source_type.value.lower(),
              entity_id=d.upload_id or d.camera_id,
              details={"confidence": d.confidence, "people_count": d.people_count,
                       "video_offset_seconds": d.video_offset_seconds})
        db.commit()
        return {"result": "logged_too_few_people", "incident_id": None}
    image = evidence.decode(d.image_base64) if d.image_base64 else None

    # Two detections at the same moment could both try to open an incident; the database
    # rule lets only one win, and the other one then updates it.
    for _ in range(2):
        try:
            return _handle(db, d, location, image)
        except IntegrityError:
            db.rollback()
    raise RuntimeError("Could not record the detection")


def _handle(db: Session, d: DetectionIn, location: str, image) -> dict:
    current = now()
    group = hazard_group(d.event_type)
    same_place = [_source_filter(d), Incident.hazard_group == group]

    open_incident = db.scalar(select(Incident).where(
        *same_place, Incident.status.in_([s.value for s in OPEN_STATUSES])).with_for_update())
    if open_incident is not None:
        result, event, extra = _update_open(db, open_incident, d, image, current)
        db.commit()
        if event:
            live.publish(live.to_security(event, {**summary(open_incident), **extra}))
        return {"result": result, "incident_id": str(open_incident.incident_id)}

    cooldown_start = current - timedelta(seconds=settings.incident_cooldown_seconds)
    recently_ended = db.scalar(select(Incident.incident_id).where(
        *same_place, Incident.status.in_([S.DISMISSED.value, S.CLOSED.value]),
        Incident.closed_at >= cooldown_start).limit(1))
    if recently_ended is not None:
        return {"result": "ignored_cooldown", "incident_id": None}

    weak_smoke = d.event_type == EventType.SMOKE and d.confidence < settings.low_confidence_threshold
    if weak_smoke:
        logged = db.scalar(select(Incident).where(
            *same_place, Incident.status == S.LOGGED.value, Incident.last_seen_at >= cooldown_start)
            .order_by(Incident.last_seen_at.desc()).limit(1).with_for_update())
        if logged is not None:
            logged.last_seen_at = current
            logged.detection_count += 1
            if d.confidence > logged.confidence_score:
                logged.confidence_score = d.confidence
            db.commit()
            return {"result": "logged_updated", "incident_id": str(logged.incident_id)}

    incident = Incident(
        incident_id=uuid.uuid4(), source_type=d.source_type.value, camera_id=d.camera_id,
        upload_id=d.upload_id, event_type=d.event_type.value, confidence_score=d.confidence,
        severity=(Severity.LOW if weak_smoke else default_severity(d.event_type, d.confidence)).value,
        location=location, priority=Priority.NORMAL.value, status=S.DETECTED.value,
        detected_at=current, last_seen_at=current, detection_count=1)
    _set_evidence(incident, image, d)
    db.add(incident)
    audit(db, "INCIDENT_DETECTED", entity_type="incident", entity_id=incident.incident_id,
          details={"event_type": d.event_type.value, "source_type": d.source_type.value,
                   "confidence": d.confidence})
    target = S.LOGGED if weak_smoke else S.PENDING_REVIEW
    states.move(db, incident, target, performed_by=None)
    db.commit()
    if target == S.PENDING_REVIEW:
        live.publish(live.to_security("INCIDENT_NEW", summary(incident)))
        return {"result": "created", "incident_id": str(incident.incident_id)}
    return {"result": "logged", "incident_id": str(incident.incident_id)}


def _update_open(db: Session, incident: Incident, d: DetectionIn, image, current) -> tuple[str, str | None, dict]:
    """Updates an open incident. Returns (result, live event for Security or None, extra event data)."""
    incident.last_seen_at = current
    incident.detection_count += 1
    frozen = S(incident.status) in REVIEWED_STATUSES

    if incident.event_type == EventType.SMOKE.value and d.event_type == EventType.FIRE:
        # Smoke turned out to be fire: same incident, now FIRE.
        incident.event_type = EventType.FIRE.value
        incident.severity = higher(incident.severity, default_severity(EventType.FIRE))
        if frozen:
            incident.priority = Priority.URGENT.value  # highlight: confirmed as smoke, now fire
        else:
            incident.confidence_score = d.confidence
            _set_evidence(incident, image, d)
        audit(db, "INCIDENT_UPGRADED", entity_type="incident", entity_id=incident.incident_id,
              details={"from": "SMOKE", "to": "FIRE", "after_review": frozen})
        extra = {}
        if frozen:
            # Students were told "smoke": give Security a ready fire alert. Never sent automatically.
            action, text = alert_texts.draft(EventType.FIRE, incident.location)
            extra["suggested_alert"] = {"action_type": action.value, "instructions": text}
        return "upgraded_to_fire", "INCIDENT_UPGRADED", extra

    if incident.event_type == EventType.FIRE.value and d.event_type == EventType.SMOKE:
        return "updated", None, {}  # fire already open: smoke only refreshes the times

    if not frozen and d.confidence > incident.confidence_score:
        was_borderline = is_borderline(incident.event_type, incident.confidence_score)
        incident.confidence_score = d.confidence
        _set_evidence(incident, image, d)
        if was_borderline and not is_borderline(incident.event_type, d.confidence):
            # No longer borderline. A severity that Security changed by hand is kept.
            if incident.severity == settings.severity_violence_borderline:
                incident.severity = higher(incident.severity, default_severity(d.event_type))
            audit(db, "INCIDENT_UPGRADED", entity_type="incident", entity_id=incident.incident_id,
                  details={"from": "BORDERLINE", "to": "VIOLENCE", "severity": incident.severity})
            return "upgraded_from_borderline", "INCIDENT_UPGRADED", {}
    return "updated", None, {}


def _set_evidence(incident: Incident, image, d: DetectionIn) -> None:
    """The best frame so far: its image and, for uploads, its time in the video."""
    if image:
        incident.evidence_uri = evidence.save(incident.incident_id, *image)
    if d.video_offset_seconds is not None:
        incident.video_offset_seconds = d.video_offset_seconds
