"""Wellbeing schema: consent, Bloom chats, check-ins, journals, trends, therapist alerts (12 tables).

Revision ID: 0006_wellbeing
Revises: 0005_education
Create Date: 2026-12-18 18:19:46.912086
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0006_wellbeing'
down_revision = '0005_education'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS wellbeing")
    op.create_table('calming_activity',
    sa.Column('activity_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=80), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('duration_minutes', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('activity_id'),
    schema='wellbeing'
    )
    op.create_table('safety_reply',
    sa.Column('reply_id', sa.UUID(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('help_options', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('reviewed_by', sa.String(length=120), nullable=True),
    sa.PrimaryKeyConstraint('reply_id'),
    schema='wellbeing'
    )
    op.create_table('check_in',
    sa.Column('check_in_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('mood', sa.SmallInteger(), nullable=False),
    sa.Column('stress', sa.SmallInteger(), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('mood BETWEEN 1 AND 5', name='ck_check_in_mood'),
    sa.CheckConstraint('stress BETWEEN 1 AND 5', name='ck_check_in_stress'),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('check_in_id'),
    schema='wellbeing'
    )
    op.create_index('ix_check_in_student', 'check_in', ['student_id', 'submitted_at'], unique=False, schema='wellbeing')
    op.create_table('consent_record',
    sa.Column('consent_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('analysis_allowed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('tracking_allowed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('chat_history_allowed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('therapist_access_allowed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('academic_sharing_allowed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('consent_id'),
    schema='wellbeing'
    )
    op.create_index('ix_consent_record_student', 'consent_record', ['student_id', 'updated_at'], unique=False, schema='wellbeing')
    op.create_table('conversation',
    sa.Column('conversation_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('context_summary_encrypted', sa.LargeBinary(), nullable=True),
    sa.Column('summary_through_no', sa.Integer(), server_default='0', nullable=False),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('conversation_id'),
    schema='wellbeing'
    )
    op.create_index('ix_conversation_student_id', 'conversation', ['student_id'], unique=False, schema='wellbeing')
    op.create_table('journal_entry',
    sa.Column('entry_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('encrypted_text', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('entry_id'),
    schema='wellbeing'
    )
    op.create_index('ix_journal_entry_student_id', 'journal_entry', ['student_id'], unique=False, schema='wellbeing')
    op.create_table('study_schedule',
    sa.Column('schedule_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('schedule_id'),
    schema='wellbeing'
    )
    op.create_table('wellbeing_trend',
    sa.Column('trend_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('baseline_mood', sa.Numeric(precision=4, scale=2), nullable=True),
    sa.Column('baseline_stress', sa.Numeric(precision=4, scale=2), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='INSUFFICIENT_DATA', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('INSUFFICIENT_DATA', 'STABLE', 'SUSTAINED_DECLINE')", name='ck_wellbeing_trend_status'),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('trend_id'),
    sa.UniqueConstraint('student_id'),
    schema='wellbeing'
    )
    op.create_table('message',
    sa.Column('conversation_id', sa.UUID(), nullable=False),
    sa.Column('message_no', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('sender', sa.String(length=10), nullable=False),
    sa.Column('encrypted_text', sa.LargeBinary(), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('risk_level', sa.SmallInteger(), nullable=True),
    sa.Column('risk_label', sa.String(length=20), nullable=True),
    sa.Column('confidence', sa.Numeric(precision=4, scale=3), nullable=True),
    sa.Column('safety_reply_id', sa.UUID(), nullable=True),
    sa.Column('activity_id', sa.UUID(), nullable=True),
    sa.Column('agent', sa.String(length=10), nullable=True),
    sa.CheckConstraint("agent IN ('SUPPORT', 'PLANNING')", name='ck_message_agent'),
    sa.CheckConstraint("risk_label <> 'CHECK_FAILED' OR risk_level IS NULL", name='ck_message_failed_check_has_no_level'),
    sa.CheckConstraint("risk_label IN ('SAFE', 'SELF_HARM', 'THREATS_TO_OTHERS', 'CHECK_FAILED')", name='ck_message_risk_label'),
    sa.CheckConstraint("sender IN ('STUDENT', 'BLOOM')", name='ck_message_sender'),
    sa.CheckConstraint('risk_level BETWEEN 0 AND 3', name='ck_message_risk_level'),
    sa.ForeignKeyConstraint(['activity_id'], ['wellbeing.calming_activity.activity_id'], ),
    sa.ForeignKeyConstraint(['conversation_id'], ['wellbeing.conversation.conversation_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['safety_reply_id'], ['wellbeing.safety_reply.reply_id'], ),
    sa.PrimaryKeyConstraint('conversation_id', 'message_no'),
    schema='wellbeing'
    )
    op.create_table('study_task',
    sa.Column('schedule_id', sa.UUID(), nullable=False),
    sa.Column('task_no', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('title', sa.String(length=80), nullable=False),
    sa.Column('deadline', sa.DateTime(timezone=True), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('weekday', sa.String(length=3), nullable=True),
    sa.Column('start_time', sa.String(length=5), nullable=True),
    sa.ForeignKeyConstraint(['schedule_id'], ['wellbeing.study_schedule.schedule_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('schedule_id', 'task_no'),
    schema='wellbeing'
    )
    op.create_table('wellbeing_alert',
    sa.Column('alert_id', sa.UUID(), nullable=False),
    sa.Column('student_id', sa.UUID(), nullable=False),
    sa.Column('trend_id', sa.UUID(), nullable=True),
    sa.Column('therapist_id', sa.UUID(), nullable=True),
    sa.Column('alert_type', sa.String(length=20), nullable=False),
    sa.Column('risk_level', sa.SmallInteger(), nullable=False),
    sa.Column('summary_encrypted', sa.LargeBinary(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='OPEN', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(alert_type = 'CRISIS' AND risk_level = 3) OR (alert_type = 'SUSTAINED_DECLINE' AND risk_level = 2 AND trend_id IS NOT NULL)", name='ck_wellbeing_alert_level'),
    sa.CheckConstraint("alert_type IN ('CRISIS', 'SUSTAINED_DECLINE')", name='ck_wellbeing_alert_type'),
    sa.CheckConstraint("status IN ('OPEN', 'IN_REVIEW', 'CLOSED')", name='ck_wellbeing_alert_status'),
    sa.ForeignKeyConstraint(['student_id'], ['core.student.user_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['therapist_id'], ['core.therapist.user_id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['trend_id'], ['wellbeing.wellbeing_trend.trend_id'], ),
    sa.PrimaryKeyConstraint('alert_id'),
    schema='wellbeing'
    )
    op.create_index('ix_wellbeing_alert_student_id', 'wellbeing_alert', ['student_id'], unique=False, schema='wellbeing')
    op.create_table('therapist_decision',
    sa.Column('decision_id', sa.UUID(), nullable=False),
    sa.Column('alert_id', sa.UUID(), nullable=False),
    sa.Column('therapist_id', sa.UUID(), nullable=True),
    sa.Column('type', sa.String(length=20), nullable=False),
    sa.Column('note_encrypted', sa.LargeBinary(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("type IN ('FOLLOW_UP', 'NO_ACTION')", name='ck_therapist_decision_type'),
    sa.ForeignKeyConstraint(['alert_id'], ['wellbeing.wellbeing_alert.alert_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['therapist_id'], ['core.therapist.user_id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('decision_id'),
    sa.UniqueConstraint('alert_id'),
    schema='wellbeing'
    )


def downgrade() -> None:
    op.drop_table('therapist_decision', schema='wellbeing')
    op.drop_index('ix_wellbeing_alert_student_id', table_name='wellbeing_alert', schema='wellbeing')
    op.drop_table('wellbeing_alert', schema='wellbeing')
    op.drop_table('study_task', schema='wellbeing')
    op.drop_table('message', schema='wellbeing')
    op.drop_table('wellbeing_trend', schema='wellbeing')
    op.drop_table('study_schedule', schema='wellbeing')
    op.drop_index('ix_journal_entry_student_id', table_name='journal_entry', schema='wellbeing')
    op.drop_table('journal_entry', schema='wellbeing')
    op.drop_index('ix_conversation_student_id', table_name='conversation', schema='wellbeing')
    op.drop_table('conversation', schema='wellbeing')
    op.drop_index('ix_consent_record_student', table_name='consent_record', schema='wellbeing')
    op.drop_table('consent_record', schema='wellbeing')
    op.drop_index('ix_check_in_student', table_name='check_in', schema='wellbeing')
    op.drop_table('check_in', schema='wellbeing')
    op.drop_table('safety_reply', schema='wellbeing')
    op.drop_table('calming_activity', schema='wellbeing')
    op.execute("DROP SCHEMA IF EXISTS wellbeing")
