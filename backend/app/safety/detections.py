"""What happens when the Safety AI service reports a detection.

1. Below the model's own threshold                        -> ignored
   Violence with 0 or 1 person and not a very high score    -> only the score is logged (audit log)
   Violence while a FIRE incident is open here              -> only the score is logged, unless two people
                                                               are close together and the score is very high
2. An open incident exists for this source and hazard      -> update it
   (FIRE and SMOKE share one incident; VIOLENCE is separate)
3. Security already dealt with this hazard here             -> ignored
   Camera: for 10 minutes after "dismissed", 1 minute after "closed" (it can start burning again)
   Uploaded video: always, it is the same recording
   Fire after dismissed smoke is never ignored
4. Smoke below the low-confidence threshold (LOW severity) -> logged only (LOGGED row)
5. Otherwise                                               -> new incident, sent to Security for review.
   Violence that is not sure enough is marked "Borderline, needs review"
"""
import uuid
from datetime import timedelta

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.service import audit, now
from app.safety import alert_texts, clips, evidence, live, states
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
    # VIOLENCE, about the scored window:
    people_count: int | None = Field(default=None, ge=0)
    people_close: bool = False  # two people close together
    confirmed: bool = False     # the window before it showed violence too, or the score is very high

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
            EventType.VIOLENCE: settings.violence_normal_floor}[event_type]


def default_severity(event_type: EventType, borderline: bool = False) -> Severity:
    if borderline:
        return Severity(settings.severity_violence_borderline)
    return Severity({EventType.FIRE: settings.severity_fire,
                     EventType.SMOKE: settings.severity_smoke,
                     EventType.VIOLENCE: settings.severity_violence}[event_type])


def higher(a: str, b: Severity) -> str:
    return max(Severity(a), b, key=SEVERITY_ORDER.index).value


def is_borderline(d: DetectionIn) -> bool:
    """Violence below the alert score, or above it in one window only. A sure detection later removes the mark."""
    if d.event_type != EventType.VIOLENCE or d.confidence >= settings.violence_fast_alert:
        return False
    return d.confidence < settings.violence_alert_threshold or not d.confirmed


def _too_few_people(d: DetectionIn) -> bool:
    needed = {0: settings.violence_0person_override, 1: settings.violence_1person_override}.get(d.people_count)
    return needed is not None and d.confidence < needed


def _hidden_by_fire(db: Session, d: DetectionIn) -> bool:
    """Flames can look like fighting. A fire that Security dismissed or closed hides nothing."""
    if d.people_close and d.confidence >= settings.violence_fast_alert:
        return False
    return db.scalar(select(Incident.incident_id).where(
        _source_filter(d), Incident.event_type == EventType.FIRE.value,
        Incident.status.in_([s.value for s in OPEN_STATUSES])).limit(1)) is not None


def summary(incident: Incident) -> dict:
    """What Security sees about an incident (live and in lists)."""
    return {
        "incident_id": str(incident.incident_id),
        "status": incident.status, "event_type": incident.event_type, "severity": incident.severity,
        "priority": incident.priority, "location": incident.location,
        "confidence_score": incident.confidence_score, "source_type": incident.source_type,
        "review_note": "Borderline, needs review" if incident.borderline else None,
        "camera_id": str(incident.camera_id) if incident.camera_id else None,
        "upload_id": str(incident.upload_id) if incident.upload_id else None,
        "detected_at": incident.detected_at, "last_seen_at": incident.last_seen_at,
        "detection_count": incident.detection_count, "has_evidence": incident.evidence_uri is not None,
        "video_offset_seconds": incident.video_offset_seconds,
        "escalated_at": incident.escalated_at, "reviewed_at": incident.reviewed_at,
        "closed_at": incident.closed_at,
        "clips": [clips.summary(c) for c in incident.clips if c.deleted_at is None],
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
    reason = None
    if d.event_type == EventType.VIOLENCE:
        # Checked before anything else, so such a score cannot strengthen an open incident either.
        reason = ("TOO_FEW_PEOPLE" if _too_few_people(d) else
                  "SUPPRESSED_FIRE_ACTIVE" if _hidden_by_fire(db, d) else None)
    if reason:
        audit(db, f"VIOLENCE_{reason}", entity_type=d.source_type.value.lower(),
              entity_id=d.upload_id or d.camera_id,
              details={"confidence": d.confidence, "people_count": d.people_count,
                       "video_offset_seconds": d.video_offset_seconds})
        db.commit()
        return {"result": f"logged_{reason.lower()}", "incident_id": None}
    image = evidence.decode(d.image_base64) if d.image_base64 else None

    # Two detections at the same moment could both try to open an incident; the database
    # rule lets only one win, and the other one then updates it.
    for _ in range(2):
        try:
            return _handle(db, d, location, image)
        except IntegrityError:
            db.rollback()
    raise RuntimeError("Could not record the detection")


def _already_dealt_with(db: Session, d: DetectionIn, same_place: list, current) -> bool:
    dismissed, closed = Incident.status == S.DISMISSED.value, Incident.status == S.CLOSED.value
    if d.event_type == EventType.FIRE:
        dismissed = and_(dismissed, Incident.event_type == EventType.FIRE.value)
    if d.source_type == SourceType.CAMERA:
        dismissed = and_(dismissed, Incident.closed_at >= current - timedelta(
            seconds=settings.dismissed_cooldown_seconds))
        closed = and_(closed, Incident.closed_at >= current - timedelta(seconds=settings.incident_cooldown_seconds))
    return db.scalar(select(Incident.incident_id).where(*same_place, or_(dismissed, closed)).limit(1)) is not None


def _handle(db: Session, d: DetectionIn, location: str, image) -> dict:
    current = now()
    group = hazard_group(d.event_type)
    same_place = [_source_filter(d), Incident.hazard_group == group]

    open_incident = db.scalar(select(Incident).where(
        *same_place, Incident.status.in_([s.value for s in OPEN_STATUSES])).with_for_update())
    if open_incident is not None:
        result, event, extra = _update_open(db, open_incident, d, image, current)
        db.commit()
        if result == "upgraded_to_fire":
            _record(db, open_incident)
        if event:
            live.publish(live.to_security(event, {**summary(open_incident), **extra}))
        return {"result": result, "incident_id": str(open_incident.incident_id)}

    cooldown_start = current - timedelta(seconds=settings.incident_cooldown_seconds)
    if _already_dealt_with(db, d, same_place, current):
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

    borderline = is_borderline(d)
    incident = Incident(
        incident_id=uuid.uuid4(), source_type=d.source_type.value, camera_id=d.camera_id,
        upload_id=d.upload_id, event_type=d.event_type.value, confidence_score=d.confidence,
        severity=(Severity.LOW if weak_smoke else default_severity(d.event_type, borderline)).value,
        borderline=borderline, location=location, priority=Priority.NORMAL.value, status=S.DETECTED.value,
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
        _record(db, incident)
        live.publish(live.to_security("INCIDENT_NEW", summary(incident)))
        return {"result": "created", "incident_id": str(incident.incident_id)}
    return {"result": "logged", "incident_id": str(incident.incident_id)}


def _record(db: Session, incident: Incident) -> None:
    """Live cameras only. An uploaded video can be watched anyway."""
    clips.start(incident.camera_id, incident.incident_id, incident.event_type)
    db.refresh(incident, ["clips"])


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

    if not frozen:
        if d.confidence > incident.confidence_score:
            incident.confidence_score = d.confidence
            _set_evidence(incident, image, d)
        if incident.borderline and not is_borderline(d):
            # Sure now. A severity that Security changed by hand is kept.
            incident.borderline = False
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
