"""Education update, part 6 (the study timer): the finished rounds, with course, Cairo day and length.

Only a new table is added: nothing old is changed or deleted.

Revision ID: 0016_study_timer
Revises: 0015_dalil
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import op

revision = "0016_study_timer"
down_revision = "0015_dalil"
branch_labels = None
depends_on = None

S = "education"


def upgrade() -> None:
    op.create_table(
        "study_round",
        sa.Column("round_id", sa.UUID(), primary_key=True),
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("lecture_id", sa.UUID(), sa.ForeignKey("education.lecture.lecture_id", ondelete="SET NULL"), nullable=True),
        sa.Column("course_id", sa.UUID(), sa.ForeignKey("education.course.course_id", ondelete="SET NULL"), nullable=True),
        sa.Column("minutes", sa.SmallInteger(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("minutes BETWEEN 1 AND 120", name="ck_study_round_minutes"),
        schema=S)
    op.create_index("ix_study_round_student_day", "study_round", ["student_id", "day"], schema=S)


def downgrade() -> None:
    op.drop_index("ix_study_round_student_day", table_name="study_round", schema=S)
    op.drop_table("study_round", schema=S)
