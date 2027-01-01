"""Recorded moments of live dangers.

Revision ID: 0010_incident_clip
Revises: 0009_course_management
Create Date: 2027-01-01
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0010_incident_clip"
down_revision = "0009_course_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incident_clip",
        sa.Column("clip_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("incident_id", UUID(as_uuid=True),
                  sa.ForeignKey("safety.incident.incident_id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=False),
        sa.Column("moment_seconds", sa.Float(), nullable=False),
        sa.Column("complete", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("event_type IN ('FIRE', 'SMOKE', 'VIOLENCE')", name="ck_incident_clip_event_type"),
        sa.UniqueConstraint("incident_id", "event_type", name="uq_incident_clip"),
        schema="safety",
    )


def downgrade() -> None:
    op.drop_table("incident_clip", schema="safety")
