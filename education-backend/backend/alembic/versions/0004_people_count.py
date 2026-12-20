"""People count per uploaded video (step 2D).

Revision ID: 0004_people_count
Revises: 0003_video_uploads
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_people_count"
down_revision = "0003_video_uploads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("video_upload", sa.Column("max_people_count", sa.Integer(), nullable=True), schema="safety")


def downgrade() -> None:
    op.drop_column("video_upload", "max_people_count", schema="safety")
