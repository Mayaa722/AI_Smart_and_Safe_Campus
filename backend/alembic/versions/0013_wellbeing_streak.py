"""Well-being update, part 3 (the streak): the days a student wrote to Joud, and the day Joud's reminder was closed.

Only new things are added: nothing old is changed or deleted. A chat day keeps only the Cairo date, never a text.

Revision ID: 0013_wellbeing_streak
Revises: 0012_wellbeing_update
Create Date: 2027-01-02
"""
import sqlalchemy as sa
from alembic import op

revision = "0013_wellbeing_streak"
down_revision = "0012_wellbeing_update"
branch_labels = None
depends_on = None

S = "wellbeing"


def upgrade() -> None:
    op.create_table(
        "chat_day",
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        schema=S)
    op.add_column("student_state", sa.Column("reminder_closed_on", sa.Date(), nullable=True), schema=S)


def downgrade() -> None:
    op.drop_column("student_state", "reminder_closed_on", schema=S)
    op.drop_table("chat_day", schema=S)
