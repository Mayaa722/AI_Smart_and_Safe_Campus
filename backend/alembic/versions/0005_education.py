"""Education schema: courses, lectures, AI content, quizzes, tutor chats (17 tables).

Revision ID: 0005_education
Revises: 0004_people_count
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_education"
down_revision = "0004_people_count"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS education")
    op.create_table('course',
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.PrimaryKeyConstraint('course_id'),
    sa.UniqueConstraint('code'),
    schema='education'
    )
    op.create_table('lecture',
    sa.Column('lecture_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['education.course.course_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('lecture_id'),
    sa.UniqueConstraint('course_id', 'sequence', name='uq_lecture_course_sequence'),
    schema='education'
    )
    op.create_table('course_assignment',
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('professor_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['education.course.course_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['professor_id'], ['core.professor.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('course_id', 'professor_id'),
    schema='education'
    )
    op.create_table('enrollment',
    sa.Column('enrollment_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('enrolled_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='ACTIVE', nullable=False),
    sa.CheckConstraint("status IN ('ACTIVE', 'DROPPED')", name='ck_enrollment_status'),
    sa.ForeignKeyConstraint(['course_id'], ['education.course.course_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('enrollment_id'),
    sa.UniqueConstraint('student_id', 'course_id', name='uq_enrollment_student_course'),
    schema='education'
    )
    op.create_table('lecture_concept',
    sa.Column('concept_id', sa.UUID(), nullable=False),
    sa.Column('lecture_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('definition', sa.Text(), nullable=False),
    sa.Column('citations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['lecture_id'], ['education.lecture.lecture_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('concept_id'),
    sa.UniqueConstraint('lecture_id', 'name', name='uq_lecture_concept_name'),
    schema='education'
    )
    op.create_table('lecture_material',
    sa.Column('material_id', sa.UUID(), nullable=False),
    sa.Column('lecture_id', sa.UUID(), nullable=False),
    sa.Column('uploaded_by', sa.UUID(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('media_type', sa.String(length=100), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('storage_uri', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='UPLOADED', nullable=False),
    sa.Column('failure_reason', sa.Text(), nullable=True),
    sa.Column('uploaded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('UPLOADED', 'PROCESSING', 'READY', 'FAILED')", name='ck_lecture_material_status'),
    sa.ForeignKeyConstraint(['lecture_id'], ['education.lecture.lecture_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['core.professor.user_id'], ),
    sa.PrimaryKeyConstraint('material_id'),
    schema='education'
    )
    op.create_index('ix_lecture_material_lecture_id', 'lecture_material', ['lecture_id'], unique=False, schema='education')
    op.create_table('tutor_session',
    sa.Column('session_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('lecture_id', sa.UUID(), nullable=False),
    sa.Column('mode', sa.String(length=20), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("mode IN ('DIRECT', 'HINT', 'SOCRATIC', 'PRACTICE')", name='ck_tutor_session_mode'),
    sa.ForeignKeyConstraint(['lecture_id'], ['education.lecture.lecture_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('session_id'),
    schema='education'
    )
    op.create_index('ix_tutor_session_student_id', 'tutor_session', ['student_id'], unique=False, schema='education')
    op.create_table('generated_educational_content',
    sa.Column('content_id', sa.UUID(), nullable=False),
    sa.Column('lecture_id', sa.UUID(), nullable=False),
    sa.Column('material_id', sa.UUID(), nullable=False),
    sa.Column('content_type', sa.String(length=20), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('body', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('citations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='VALIDATED', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('reviewed_by', sa.UUID(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("content_type IN ('SUMMARY', 'EXPLANATION')", name='ck_content_type'),
    sa.CheckConstraint("status <> 'PUBLISHED' OR (reviewed_by IS NOT NULL AND published_at IS NOT NULL)", name='ck_content_published_is_reviewed'),
    sa.CheckConstraint("status IN ('VALIDATED', 'APPROVED', 'PUBLISHED', 'REJECTED')", name='ck_content_status'),
    sa.ForeignKeyConstraint(['lecture_id'], ['education.lecture.lecture_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['material_id'], ['education.lecture_material.material_id'], ),
    sa.ForeignKeyConstraint(['reviewed_by'], ['core.professor.user_id'], ),
    sa.PrimaryKeyConstraint('content_id'),
    sa.UniqueConstraint('lecture_id', 'content_type', 'version', name='uq_content_version'),
    schema='education'
    )
    op.create_table('quiz',
    sa.Column('quiz_id', sa.UUID(), nullable=False),
    sa.Column('lecture_id', sa.UUID(), nullable=False),
    sa.Column('material_id', sa.UUID(), nullable=False),
    sa.Column('mode', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('difficulty', sa.String(length=20), nullable=True),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('frozen', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("mode IN ('SELF_PRACTICE', 'LIVE_CLASS')", name='ck_quiz_mode'),
    sa.CheckConstraint("status IN ('DRAFT', 'APPROVED', 'READY')", name='ck_quiz_status'),
    sa.ForeignKeyConstraint(['created_by'], ['core.user.user_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['lecture_id'], ['education.lecture.lecture_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['material_id'], ['education.lecture_material.material_id'], ),
    sa.PrimaryKeyConstraint('quiz_id'),
    schema='education'
    )
    op.create_index('ix_quiz_created_by', 'quiz', ['created_by'], unique=False, schema='education')
    op.create_table('tutor_message',
    sa.Column('message_id', sa.UUID(), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=False),
    sa.Column('sender', sa.String(length=20), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('citations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("sender IN ('STUDENT', 'TUTOR')", name='ck_tutor_message_sender'),
    sa.ForeignKeyConstraint(['session_id'], ['education.tutor_session.session_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('message_id'),
    schema='education'
    )
    op.create_index('ix_tutor_message_session_id', 'tutor_message', ['session_id', 'sent_at'], unique=False, schema='education')
    op.create_table('quiz_attempt',
    sa.Column('attempt_id', sa.UUID(), nullable=False),
    sa.Column('quiz_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='IN_PROGRESS', nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('quiz_version', sa.Integer(), nullable=False),
    sa.CheckConstraint("status IN ('IN_PROGRESS', 'SUBMITTED')", name='ck_quiz_attempt_status'),
    sa.ForeignKeyConstraint(['quiz_id'], ['education.quiz.quiz_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('attempt_id'),
    schema='education'
    )
    op.create_index('ix_quiz_attempt_student_id', 'quiz_attempt', ['student_id'], unique=False, schema='education')
    op.create_table('quiz_question',
    sa.Column('question_id', sa.UUID(), nullable=False),
    sa.Column('quiz_id', sa.UUID(), nullable=False),
    sa.Column('concept_id', sa.UUID(), nullable=True),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('prompt', sa.Text(), nullable=False),
    sa.Column('question_type', sa.String(length=30), nullable=False),
    sa.Column('points', sa.Integer(), server_default='1', nullable=False),
    sa.Column('citations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.CheckConstraint("question_type IN ('MULTIPLE_CHOICE')", name='ck_quiz_question_type'),
    sa.ForeignKeyConstraint(['concept_id'], ['education.lecture_concept.concept_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['quiz_id'], ['education.quiz.quiz_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('question_id'),
    sa.UniqueConstraint('quiz_id', 'position', name='uq_quiz_question_position'),
    schema='education'
    )
    op.create_table('answer_option',
    sa.Column('option_id', sa.UUID(), nullable=False),
    sa.Column('question_id', sa.UUID(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['question_id'], ['education.quiz_question.question_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('option_id'),
    sa.UniqueConstraint('question_id', 'position', name='uq_answer_option_position'),
    schema='education'
    )
    op.create_table('assessment_result',
    sa.Column('result_id', sa.UUID(), nullable=False),
    sa.Column('attempt_id', sa.UUID(), nullable=False),
    sa.Column('score', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('max_score', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('evaluated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['attempt_id'], ['education.quiz_attempt.attempt_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('result_id'),
    sa.UniqueConstraint('attempt_id'),
    schema='education'
    )
    op.create_table('answer_key',
    sa.Column('question_id', sa.UUID(), nullable=False),
    sa.Column('correct_option_id', sa.UUID(), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['correct_option_id'], ['education.answer_option.option_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['question_id'], ['education.quiz_question.question_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('question_id'),
    schema='education'
    )
    op.create_table('student_answer',
    sa.Column('answer_id', sa.UUID(), nullable=False),
    sa.Column('attempt_id', sa.UUID(), nullable=False),
    sa.Column('question_id', sa.UUID(), nullable=False),
    sa.Column('selected_option_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['attempt_id'], ['education.quiz_attempt.attempt_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['question_id'], ['education.quiz_question.question_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['selected_option_id'], ['education.answer_option.option_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('answer_id'),
    sa.UniqueConstraint('attempt_id', 'question_id', name='uq_student_answer_question'),
    schema='education'
    )
    op.create_table('question_evaluation',
    sa.Column('answer_id', sa.UUID(), nullable=False),
    sa.Column('awarded_points', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('correct', sa.Boolean(), nullable=False),
    sa.Column('explanation', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['answer_id'], ['education.student_answer.answer_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('answer_id'),
    schema='education'
    )


def downgrade() -> None:
    op.drop_table('question_evaluation', schema='education')
    op.drop_table('student_answer', schema='education')
    op.drop_table('answer_key', schema='education')
    op.drop_table('assessment_result', schema='education')
    op.drop_table('answer_option', schema='education')
    op.drop_table('quiz_question', schema='education')
    op.drop_index('ix_quiz_attempt_student_id', table_name='quiz_attempt', schema='education')
    op.drop_table('quiz_attempt', schema='education')
    op.drop_index('ix_tutor_message_session_id', table_name='tutor_message', schema='education')
    op.drop_table('tutor_message', schema='education')
    op.drop_index('ix_quiz_created_by', table_name='quiz', schema='education')
    op.drop_table('quiz', schema='education')
    op.drop_table('generated_educational_content', schema='education')
    op.drop_index('ix_tutor_session_student_id', table_name='tutor_session', schema='education')
    op.drop_table('tutor_session', schema='education')
    op.drop_index('ix_lecture_material_lecture_id', table_name='lecture_material', schema='education')
    op.drop_table('lecture_material', schema='education')
    op.drop_table('lecture_concept', schema='education')
    op.drop_table('enrollment', schema='education')
    op.drop_table('course_assignment', schema='education')
    op.drop_table('lecture', schema='education')
    op.drop_table('course', schema='education')
    op.execute("DROP SCHEMA IF EXISTS education")
