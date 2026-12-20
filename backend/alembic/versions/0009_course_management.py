"""Course management: student lists, exams, assignments, grades, announcements, and lectures that can be hidden.

Revision ID: 0009_course_management
Revises: 0008_student_files
Create Date: 2026-12-20
"""
import sqlalchemy as sa
from alembic import op

revision = "0009_course_management"
down_revision = "0008_student_files"
branch_labels = None
depends_on = None

S = "education"


def _id(name: str):
    return sa.Column(name, sa.UUID(), primary_key=True)


def _fk(name: str, target: str, ondelete: str, **kwargs):
    return sa.Column(name, sa.UUID(), sa.ForeignKey(target, ondelete=ondelete), nullable=False, **kwargs)


def _time(name: str, required: bool = True):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=not required,
                     server_default=sa.func.now() if required else None)


def upgrade() -> None:
    op.add_column("lecture", _time("hidden_at", False), schema=S)

    op.create_table(
        "participant", _id("participant_id"), _fk("course_id", f"{S}.course.course_id", "CASCADE"),
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="SET NULL"), nullable=True),
        sa.Column("student_number", sa.String(40), nullable=False), sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False), _time("added_at"), _time("removed_at", False),
        sa.UniqueConstraint("course_id", "student_number", name="uq_participant_number"), schema=S)
    op.create_index("uq_participant_email", "participant", ["course_id", "email"], unique=True, schema=S,
                    postgresql_where=sa.text("removed_at IS NULL"))
    op.create_index("ix_participant_student_id", "participant", ["student_id"], schema=S)

    op.create_table(
        "announcement", _id("announcement_id"), _fk("course_id", f"{S}.course.course_id", "CASCADE"),
        _fk("posted_by", "core.professor.user_id", "CASCADE"), sa.Column("title", sa.String(200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False), _time("posted_at"), schema=S)
    op.create_index("ix_announcement_course_id", "announcement", ["course_id", "posted_at"], schema=S)

    op.create_table(
        "grade_item", _id("item_id"), _fk("course_id", f"{S}.course.course_id", "CASCADE"),
        sa.Column("kind", sa.String(20), nullable=False), sa.Column("title", sa.String(200), nullable=False),
        sa.Column("instructions", sa.Text(), server_default="", nullable=False), _time("due_at", False),
        sa.Column("max_score", sa.Numeric(6, 2), nullable=False), _time("published_at", False), _time("created_at"),
        sa.CheckConstraint("kind IN ('EXAM', 'ASSIGNMENT')", name="ck_grade_item_kind"),
        sa.CheckConstraint("max_score > 0", name="ck_grade_item_max_score"), schema=S)
    op.create_index("ix_grade_item_course_id", "grade_item", ["course_id"], schema=S)

    op.create_table(
        "grade", _fk("item_id", f"{S}.grade_item.item_id", "CASCADE", primary_key=True),
        _fk("participant_id", f"{S}.participant.participant_id", "CASCADE", primary_key=True),
        sa.Column("score", sa.Numeric(6, 2), nullable=False),
        sa.Column("feedback", sa.Text(), server_default="", nullable=False), _time("updated_at"),
        sa.CheckConstraint("score >= 0", name="ck_grade_score"), schema=S)

    op.create_table(
        "submission", _id("submission_id"), _fk("item_id", f"{S}.grade_item.item_id", "CASCADE"),
        _fk("student_id", "core.student.user_id", "CASCADE"), sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("media_type", sa.String(100), nullable=False), sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_uri", sa.String(500), nullable=False), _time("submitted_at"),
        sa.UniqueConstraint("item_id", "student_id", name="uq_submission_student"), schema=S)


def downgrade() -> None:
    for table in ("submission", "grade", "grade_item", "announcement", "participant"):
        op.drop_table(table, schema=S)
    op.drop_column("lecture", "hidden_at", schema=S)
