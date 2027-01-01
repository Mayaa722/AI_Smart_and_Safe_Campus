"""Tables of the "safety" schema: cameras, uploads, incidents, alerts and medical requests.

Names follow the Safety ERD and class diagram in snake_case.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Computed, DateTime, Float, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

SCHEMA = "safety"


class EventType(str, enum.Enum):
    FIRE = "FIRE"
    SMOKE = "SMOKE"
    VIOLENCE = "VIOLENCE"


class Severity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SEVERITY_ORDER = [Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]


class Priority(str, enum.Enum):
    NORMAL = "NORMAL"
    URGENT = "URGENT"


class SourceType(str, enum.Enum):
    CAMERA = "CAMERA"
    UPLOAD = "UPLOAD"


class IncidentStatus(str, enum.Enum):
    """States of SM-S01 (Safety incident lifecycle)."""
    DETECTED = "DETECTED"
    LOGGED = "LOGGED"
    PENDING_REVIEW = "PENDING_REVIEW"
    FOOTAGE_REVIEW = "FOOTAGE_REVIEW"
    DISMISSED = "DISMISSED"
    CONFIRMED = "CONFIRMED"
    MEDICAL_RESPONSE = "MEDICAL_RESPONSE"
    RESPONDING = "RESPONDING"
    CLOSED = "CLOSED"


FINAL_STATUSES = {IncidentStatus.LOGGED, IncidentStatus.DISMISSED, IncidentStatus.CLOSED}
OPEN_STATUSES = set(IncidentStatus) - FINAL_STATUSES
IN_REVIEW_STATUSES = {IncidentStatus.DETECTED, IncidentStatus.PENDING_REVIEW, IncidentStatus.FOOTAGE_REVIEW}
# After Security confirms, evidence image and confidence are frozen.
REVIEWED_STATUSES = {IncidentStatus.CONFIRMED, IncidentStatus.MEDICAL_RESPONSE, IncidentStatus.RESPONDING}


class ActionType(str, enum.Enum):
    EVACUATE = "EVACUATE"
    AVOID_AREA = "AVOID_AREA"
    SHELTER_IN_PLACE = "SHELTER_IN_PLACE"


class DeliveryStatus(str, enum.Enum):
    PENDING = "PENDING"        # not yet received (user offline, or sending failed < 3 times)
    DELIVERED = "DELIVERED"    # received live, or seen when the user opened the site
    FAILED = "FAILED"          # sending to a connected user failed 3 times


class MedicalStatus(str, enum.Enum):
    PENDING = "PENDING"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DISPATCHED = "DISPATCHED"
    HANDLED = "HANDLED"


def _values(enum_class) -> str:
    return ", ".join(f"'{m.value}'" for m in enum_class)


# FIRE and SMOKE from one source are one incident; VIOLENCE is separate.
HAZARD_GROUP_SQL = "CASE WHEN event_type = 'VIOLENCE' THEN 'VIOLENCE' ELSE 'FIRE_SMOKE' END"
FINAL_SQL = ", ".join(sorted(f"'{s.value}'" for s in FINAL_STATUSES))
OPEN_INCIDENT_SQL = f"status NOT IN ({FINAL_SQL})"


def hazard_group(event_type: EventType) -> str:
    return "VIOLENCE" if event_type == EventType.VIOLENCE else "FIRE_SMOKE"


class Camera(Base):
    __tablename__ = "camera"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'OFFLINE', 'FAULT')", name="ck_camera_status"),
        {"schema": SCHEMA},
    )
    camera_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    location: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", server_default="ACTIVE")


class UploadStatus(str, enum.Enum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


class VideoUpload(Base):
    """New table (not in the ERD): an uploaded video, with the location Security entered."""
    __tablename__ = "video_upload"
    __table_args__ = (
        CheckConstraint("status IN ('UPLOADED', 'PROCESSING', 'DONE', 'FAILED')", name="ck_video_upload_status"),
        {"schema": SCHEMA},
    )
    upload_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("core.security_personnel.user_id"))
    file_name: Mapped[str] = mapped_column(String(255))
    storage_uri: Mapped[str] = mapped_column(String(500))
    location: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="UPLOADED", server_default="UPLOADED")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Added in step 2B
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    video_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Added in step 2D: the most people seen at once (shown only, never an incident)
    max_people_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Incident(Base):
    __tablename__ = "incident"
    __table_args__ = (
        CheckConstraint(f"event_type IN ({_values(EventType)})", name="ck_incident_event_type"),
        CheckConstraint(f"severity IN ({_values(Severity)})", name="ck_incident_severity"),
        CheckConstraint(f"priority IN ({_values(Priority)})", name="ck_incident_priority"),
        CheckConstraint(f"status IN ({_values(IncidentStatus)})", name="ck_incident_status"),
        CheckConstraint(
            "(source_type = 'CAMERA' AND camera_id IS NOT NULL AND upload_id IS NULL) OR "
            "(source_type = 'UPLOAD' AND upload_id IS NOT NULL AND camera_id IS NULL)",
            name="ck_incident_one_source"),
        # At most one OPEN incident per source and hazard group.
        Index("uq_incident_open_camera", "camera_id", "hazard_group", unique=True,
              postgresql_where=text(f"camera_id IS NOT NULL AND {OPEN_INCIDENT_SQL}")),
        Index("uq_incident_open_upload", "upload_id", "hazard_group", unique=True,
              postgresql_where=text(f"upload_id IS NOT NULL AND {OPEN_INCIDENT_SQL}")),
        Index("ix_incident_status", "status"),
        {"schema": SCHEMA},
    )

    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.camera.camera_id"), nullable=True)
    upload_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.video_upload.upload_id"), nullable=True)
    source_type: Mapped[str] = mapped_column(String(10))
    event_type: Mapped[str] = mapped_column(String(20))
    hazard_group: Mapped[str] = mapped_column(String(20), Computed(HAZARD_GROUP_SQL, persisted=True))
    confidence_score: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(10))
    location: Mapped[str] = mapped_column(String(200))
    priority: Mapped[str] = mapped_column(String(10), default="NORMAL", server_default="NORMAL")
    status: Mapped[str] = mapped_column(String(20))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    detection_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    evidence_uri: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Uploads only: where in the video the evidence frame is (not in the ERD).
    video_offset_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    # VIOLENCE only: not sure enough, Security sees "Borderline, needs review" (not in the ERD).
    borderline: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("core.security_personnel.user_id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    final_outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    medical_request: Mapped["MedicalRequest | None"] = relationship(back_populates="incident")
    alerts: Mapped[list["Alert"]] = relationship(back_populates="incident")
    clips: Mapped[list["IncidentClip"]] = relationship(order_by="IncidentClip.recorded_at", lazy="selectin")


class IncidentClip(Base):
    """New table (not in the ERD): the recorded moment of a live danger. Smoke that became fire has two."""
    __tablename__ = "incident_clip"
    __table_args__ = (
        CheckConstraint(f"event_type IN ({_values(EventType)})", name="ck_incident_clip_event_type"),
        UniqueConstraint("incident_id", "event_type", name="uq_incident_clip"),
        {"schema": SCHEMA},
    )
    clip_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.incident.incident_id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(20))
    seconds: Mapped[float] = mapped_column(Float)
    moment_seconds: Mapped[float] = mapped_column(Float)  # when in the clip the danger was detected
    complete: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Alert(Base):
    __tablename__ = "alert"
    __table_args__ = (
        CheckConstraint(f"action_type IN ({_values(ActionType)})", name="ck_alert_action_type"),
        {"schema": SCHEMA},
    )
    alert_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.incident.incident_id"))
    sent_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("core.security_personnel.user_id"))
    action_type: Mapped[str] = mapped_column(String(20))
    instructions: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when Security sends an updated alert for the same incident (not in the ERD).
    replaced_by_alert_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.alert.alert_id"), nullable=True)

    incident: Mapped[Incident] = relationship(back_populates="alerts")


class AlertDelivery(Base):
    """Weak entity: one row per alert and recipient."""
    __tablename__ = "alert_delivery"
    __table_args__ = (
        CheckConstraint(f"delivery_status IN ({_values(DeliveryStatus)})", name="ck_alert_delivery_status"),
        {"schema": SCHEMA},
    )
    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.alert.alert_id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("core.user.user_id", ondelete="CASCADE"), primary_key=True)
    delivery_status: Mapped[str] = mapped_column(String(10), default="PENDING", server_default="PENDING")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    alert: Mapped[Alert] = relationship()


class MedicalRequest(Base):
    __tablename__ = "medical_request"
    __table_args__ = (
        CheckConstraint(f"status IN ({_values(MedicalStatus)})", name="ck_medical_request_status"),
        {"schema": SCHEMA},
    )
    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.incident.incident_id"), unique=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("core.security_personnel.user_id"))
    handled_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("core.clinic_staff.user_id"), nullable=True)
    location: Mapped[str] = mapped_column(String(200))
    incident_type: Mapped[str] = mapped_column(String(20))
    fastest_route: Mapped[str | None] = mapped_column(Text, nullable=True)  # GRAD II
    status: Mapped[str] = mapped_column(String(15), default="PENDING", server_default="PENDING")
    clinical_outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    incident: Mapped[Incident] = relationship(back_populates="medical_request")
