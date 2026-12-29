"""Read mode and the professor's tutor: a tutor chat belongs to a student or to a professor, a professor can be the
sender, and a question can carry the selected part of a text it is about.

Revision ID: 0011_read_mode
Revises: 0010_nexora
Create Date: 2026-12-29
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_read_mode"
down_revision = "0010_nexora"
branch_labels = None
depends_on = None

S = "education"


def upgrade() -> None:
    op.alter_column("tutor_session", "student_id", nullable=True, schema=S)
    op.add_column("tutor_session", sa.Column("professor_id", sa.UUID(),
                                             sa.ForeignKey("core.professor.user_id", ondelete="CASCADE"),
                                             nullable=True), schema=S)
    op.create_check_constraint("ck_tutor_session_owner", "tutor_session",
                               "(student_id IS NULL) <> (professor_id IS NULL)", schema=S)
    op.create_index("ix_tutor_session_professor_id", "tutor_session", ["professor_id"], schema=S)

    op.drop_constraint("ck_tutor_message_sender", "tutor_message", schema=S)
    op.create_check_constraint("ck_tutor_message_sender", "tutor_message",
                               "sender IN ('STUDENT', 'PROFESSOR', 'TUTOR')", schema=S)
    op.add_column("tutor_message", sa.Column("quote", JSONB, nullable=True), schema=S)


def downgrade() -> None:
    op.drop_column("tutor_message", "quote", schema=S)
    op.execute("DELETE FROM education.tutor_session WHERE professor_id IS NOT NULL")
    op.drop_constraint("ck_tutor_message_sender", "tutor_message", schema=S)
    op.create_check_constraint("ck_tutor_message_sender", "tutor_message", "sender IN ('STUDENT', 'TUTOR')", schema=S)
    op.drop_index("ix_tutor_session_professor_id", "tutor_session", schema=S)
    op.drop_constraint("ck_tutor_session_owner", "tutor_session", schema=S)
    op.drop_column("tutor_session", "professor_id", schema=S)
    op.alter_column("tutor_session", "student_id", nullable=False, schema=S)
