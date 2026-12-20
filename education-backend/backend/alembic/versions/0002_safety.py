"""Safety schema: cameras, uploads, incidents, alerts, alert deliveries, medical requests.

Revision ID: 0002_safety
Revises: 0001_core
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_safety"
down_revision = "0001_core"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
OPEN = "status NOT IN ('CLOSED', 'DISMISSED', 'LOGGED')"
STATUSES = ("'DETECTED', 'LOGGED', 'PENDING_REVIEW', 'FOOTAGE_REVIEW', 'DISMISSED', 'CONFIRMED', "
            "'MEDICAL_RESPONSE', 'RESPONDING', 'CLOSED'")


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS safety")

    op.create_table(
        "camera",
        sa.Column("camera_id", UUID, primary_key=True),
        sa.Column("location", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.CheckConstraint("status IN ('ACTIVE', 'OFFLINE', 'FAULT')", name="ck_camera_status"),
        schema="safety",
    )

    op.create_table(
        "video_upload",
        sa.Column("upload_id", UUID, primary_key=True),
        sa.Column("uploaded_by", UUID, sa.ForeignKey("core.security_personnel.user_id"), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("storage_uri", sa.String(500), nullable=False),
        sa.Column("location", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="UPLOADED"),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('UPLOADED', 'PROCESSING', 'DONE', 'FAILED')", name="ck_video_upload_status"),
        schema="safety",
    )

    op.create_table(
        "incident",
        sa.Column("incident_id", UUID, primary_key=True),
        sa.Column("camera_id", UUID, sa.ForeignKey("safety.camera.camera_id"), nullable=True),
        sa.Column("upload_id", UUID, sa.ForeignKey("safety.video_upload.upload_id"), nullable=True),
        sa.Column("source_type", sa.String(10), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("hazard_group", sa.String(20),
                  sa.Computed("CASE WHEN event_type = 'VIOLENCE' THEN 'VIOLENCE' ELSE 'FIRE_SMOKE' END",
                              persisted=True), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("location", sa.String(200), nullable=False),
        sa.Column("priority", sa.String(10), nullable=False, server_default="NORMAL"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detection_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("evidence_uri", sa.String(500), nullable=True),
        sa.Column("reviewed_by", UUID, sa.ForeignKey("core.security_personnel.user_id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissal_reason", sa.Text(), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("final_outcome", sa.Text(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("event_type IN ('FIRE', 'SMOKE', 'VIOLENCE')", name="ck_incident_event_type"),
        sa.CheckConstraint("severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')", name="ck_incident_severity"),
        sa.CheckConstraint("priority IN ('NORMAL', 'URGENT')", name="ck_incident_priority"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="ck_incident_status"),
        sa.CheckConstraint(
            "(source_type = 'CAMERA' AND camera_id IS NOT NULL AND upload_id IS NULL) OR "
            "(source_type = 'UPLOAD' AND upload_id IS NOT NULL AND camera_id IS NULL)",
            name="ck_incident_one_source"),
        schema="safety",
    )
    op.create_index("uq_incident_open_camera", "incident", ["camera_id", "hazard_group"], unique=True,
                    schema="safety", postgresql_where=sa.text(f"camera_id IS NOT NULL AND {OPEN}"))
    op.create_index("uq_incident_open_upload", "incident", ["upload_id", "hazard_group"], unique=True,
                    schema="safety", postgresql_where=sa.text(f"upload_id IS NOT NULL AND {OPEN}"))
    op.create_index("ix_incident_status", "incident", ["status"], schema="safety")

    op.create_table(
        "alert",
        sa.Column("alert_id", UUID, primary_key=True),
        sa.Column("incident_id", UUID, sa.ForeignKey("safety.incident.incident_id"), nullable=False),
        sa.Column("sent_by", UUID, sa.ForeignKey("core.security_personnel.user_id"), nullable=False),
        sa.Column("action_type", sa.String(20), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replaced_by_alert_id", UUID, sa.ForeignKey("safety.alert.alert_id"), nullable=True),
        sa.CheckConstraint("action_type IN ('EVACUATE', 'AVOID_AREA', 'SHELTER_IN_PLACE')",
                           name="ck_alert_action_type"),
        schema="safety",
    )

    op.create_table(
        "alert_delivery",
        sa.Column("alert_id", UUID, sa.ForeignKey("safety.alert.alert_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("core.user.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("delivery_status", sa.String(10), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("delivery_status IN ('PENDING', 'DELIVERED', 'FAILED')",
                           name="ck_alert_delivery_status"),
        schema="safety",
    )

    op.create_table(
        "medical_request",
        sa.Column("request_id", UUID, primary_key=True),
        sa.Column("incident_id", UUID, sa.ForeignKey("safety.incident.incident_id"), nullable=False, unique=True),
        sa.Column("requested_by", UUID, sa.ForeignKey("core.security_personnel.user_id"), nullable=False),
        sa.Column("handled_by", UUID, sa.ForeignKey("core.clinic_staff.user_id"), nullable=True),
        sa.Column("location", sa.String(200), nullable=False),
        sa.Column("incident_type", sa.String(20), nullable=False),
        sa.Column("fastest_route", sa.Text(), nullable=True),
        sa.Column("status", sa.String(15), nullable=False, server_default="PENDING"),
        sa.Column("clinical_outcome", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('PENDING', 'ACKNOWLEDGED', 'DISPATCHED', 'HANDLED')",
                           name="ck_medical_request_status"),
        schema="safety",
    )


def downgrade() -> None:
    for table in ("medical_request", "alert_delivery", "alert", "incident", "video_upload", "camera"):
        op.drop_table(table, schema="safety")
    op.execute("DROP SCHEMA IF EXISTS safety")
