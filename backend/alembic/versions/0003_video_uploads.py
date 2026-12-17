"""Video uploads (step 2B): upload progress and size, and where in the video an incident was seen.

Revision ID: 0003_video_uploads
Revises: 0002_safety
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_video_uploads"
down_revision = "0002_safety"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incident", sa.Column("video_offset_seconds", sa.Float(), nullable=True), schema="safety")
    op.add_column("video_upload", sa.Column("size_bytes", sa.BigInteger(), nullable=True), schema="safety")
    op.add_column("video_upload", sa.Column("duration_seconds", sa.Float(), nullable=True), schema="safety")
    op.add_column("video_upload", sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
                  schema="safety")
    op.add_column("video_upload", sa.Column("failure_reason", sa.Text(), nullable=True), schema="safety")
    op.add_column("video_upload", sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
                  schema="safety")
    op.add_column("video_upload", sa.Column("video_deleted_at", sa.DateTime(timezone=True), nullable=True),
                  schema="safety")


def downgrade() -> None:
    for column in ("video_deleted_at", "processed_at", "failure_reason", "progress_percent",
                   "duration_seconds", "size_bytes"):
        op.drop_column("video_upload", column, schema="safety")
    op.drop_column("incident", "video_offset_seconds", schema="safety")
