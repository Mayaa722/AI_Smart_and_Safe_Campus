"""A student's own study files: a lecture that belongs to one student and to no course.

Revision ID: 0008_student_files
Revises: 0007_violence_borderline
Create Date: 2026-12-20
"""
import sqlalchemy as sa
from alembic import op

revision = "0008_student_files"
down_revision = "0007_violence_borderline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lecture", sa.Column("owner_id", sa.UUID(), nullable=True), schema="education")
    op.create_foreign_key("fk_lecture_owner_id", "lecture", "student", ["owner_id"], ["user_id"],
                          source_schema="education", referent_schema="core", ondelete="CASCADE")
    op.create_index("ix_lecture_owner_id", "lecture", ["owner_id"], schema="education")
    op.alter_column("lecture", "course_id", nullable=True, schema="education")
    op.create_check_constraint("ck_lecture_course_or_owner", "lecture", "(course_id IS NULL) <> (owner_id IS NULL)",
                               schema="education")
    op.alter_column("lecture_material", "uploaded_by", nullable=True, schema="education")


def downgrade() -> None:
    # The old tables cannot hold students' own files. Their quizzes go first, then the files with their lecture.
    op.execute("DELETE FROM education.quiz WHERE lecture_id IN "
               "(SELECT lecture_id FROM education.lecture WHERE owner_id IS NOT NULL)")
    op.execute("DELETE FROM education.lecture WHERE owner_id IS NOT NULL")
    op.alter_column("lecture_material", "uploaded_by", nullable=False, schema="education")
    op.drop_constraint("ck_lecture_course_or_owner", "lecture", schema="education")
    op.alter_column("lecture", "course_id", nullable=False, schema="education")
    op.drop_index("ix_lecture_owner_id", table_name="lecture", schema="education")
    op.drop_constraint("fk_lecture_owner_id", "lecture", schema="education", type_="foreignkey")
    op.drop_column("lecture", "owner_id", schema="education")
