"""Education update, part 5 (Dalil, the Tutor): the level of a chat, the AI's "covered by the lecture" of an answer,
and the day the student saw Dalil's first visit.

Only new things are added: nothing old is changed or deleted. Old chats have no level and old answers no "covered".

Revision ID: 0015_dalil
Revises: 0014_wellbeing_joud_around
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import op

revision = "0015_dalil"
down_revision = "0014_wellbeing_joud_around"
branch_labels = None
depends_on = None

S = "education"


def upgrade() -> None:
    op.add_column("tutor_session", sa.Column("level", sa.SmallInteger(), nullable=True), schema=S)
    op.create_check_constraint("ck_tutor_session_level", "tutor_session", "level BETWEEN 1 AND 5", schema=S)
    op.add_column("tutor_message", sa.Column("covered", sa.String(10), nullable=True), schema=S)
    op.create_table(
        "dalil_seen",
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema=S)


def downgrade() -> None:
    op.drop_table("dalil_seen", schema=S)
    op.drop_column("tutor_message", "covered", schema=S)
    op.drop_constraint("ck_tutor_session_level", "tutor_session", schema=S)
    op.drop_column("tutor_session", "level", schema=S)
