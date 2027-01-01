"""Well-being update, part 4 (activities and Joud around Nexora).

Adds, and changes nothing old:
- calming_activity: kind, feelings and approved_by (empty: waiting for the therapist). The three fixed activities
  keep their rows; the new activities are added by the app at start, like the fixed ones.
- activity_feedback: "Did this help?" answers.
- popup_shown: which pop-up or Dalil note was shown, for the daily limit. A key, never a grade or a mood.
- student_state.last_seen_on: for "back after a week away".

Revision ID: 0014_wellbeing_joud_around
Revises: 0013_wellbeing_streak
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_wellbeing_joud_around"
down_revision = "0013_wellbeing_streak"
branch_labels = None
depends_on = None

S = "wellbeing"


def upgrade() -> None:
    op.add_column("calming_activity", sa.Column("kind", sa.String(20), nullable=True), schema=S)
    op.add_column("calming_activity", sa.Column("feelings", postgresql.JSONB(), nullable=True), schema=S)
    op.add_column("calming_activity", sa.Column("approved_by", sa.String(120), nullable=True), schema=S)
    op.create_table(
        "activity_feedback",
        sa.Column("feedback_id", sa.UUID(), primary_key=True),
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("activity_id", sa.UUID(), sa.ForeignKey(f"{S}.calming_activity.activity_id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("answer", sa.String(10), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("answer IN ('YES', 'A_LITTLE', 'NOT_TODAY')", name="ck_activity_feedback_answer"),
        schema=S)
    op.create_index("ix_activity_feedback_student", "activity_feedback", ["student_id", "answered_at"], schema=S)
    op.create_table(
        "popup_shown",
        sa.Column("shown_id", sa.UUID(), primary_key=True),
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("key", sa.String(120), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("counts", sa.Boolean(), nullable=False),
        sa.Column("shown_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("student_id", "key", name="uq_popup_shown_key"),
        sa.CheckConstraint("source IN ('joud', 'dalil')", name="ck_popup_shown_source"),
        schema=S)
    op.create_index("ix_popup_shown_day", "popup_shown", ["student_id", "day"], schema=S)
    op.add_column("student_state", sa.Column("last_seen_on", sa.Date(), nullable=True), schema=S)


def downgrade() -> None:
    op.drop_column("student_state", "last_seen_on", schema=S)
    op.drop_index("ix_popup_shown_day", "popup_shown", schema=S)
    op.drop_table("popup_shown", schema=S)
    op.drop_index("ix_activity_feedback_student", "activity_feedback", schema=S)
    op.drop_table("activity_feedback", schema=S)
    for column in ("approved_by", "feelings", "kind"):
        op.drop_column("calming_activity", column, schema=S)
