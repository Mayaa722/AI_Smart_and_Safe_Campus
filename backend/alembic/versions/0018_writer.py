"""The AI writer switch (EDUCATION_WRITER, Maya 2027-01-02): which writer and which prompt made each summary,
explanation, tutor answer and quiz, and the reason for each wrong choice of a practice question.

Only new columns, all empty for old rows: nothing old is changed or deleted. answer_key stays the server-only table.

Revision ID: 0018_writer
Revises: 0016_study_timer (in Demo_Final: 0017_incident_clip, see below)
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0018_writer"
# Numbered 0018 because Nada's 0017_incident_clip (origin/Demo_Final) also follows 0016. On this branch it follows
# 0016_study_timer. When the branches are joined, set down_revision = "0017_incident_clip" here: nothing else changes.
down_revision = "0016_study_timer"
branch_labels = None
depends_on = None

S = "education"
MADE = ("generated_educational_content", "quiz", "tutor_message")


def upgrade() -> None:
    for table in MADE:
        op.add_column(table, sa.Column("writer", sa.String(20), nullable=True), schema=S)
        op.add_column(table, sa.Column("prompt", sa.String(5), nullable=True), schema=S)
    # {option_id: why this option is wrong}. Read only when a finished attempt is reviewed.
    op.add_column("answer_key", sa.Column("wrong_reasons", JSONB(), nullable=True), schema=S)


def downgrade() -> None:
    op.drop_column("answer_key", "wrong_reasons", schema=S)
    for table in MADE:
        op.drop_column(table, "prompt", schema=S)
        op.drop_column(table, "writer", schema=S)
