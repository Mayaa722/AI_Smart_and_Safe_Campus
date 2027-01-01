"""Well-being update (Joud): one check-in a day in Cairo time, four new switches that start off, and what Joud
already showed or asked each student.

Old data: nothing is deleted. On a day with more than one check-in only the last one gets its day filled in; the
earlier ones keep day = NULL, stay in the table and are not shown.

Revision ID: 0012_wellbeing_update
Revises: 0011_read_mode
Create Date: 2027-01-01
"""
import sqlalchemy as sa
from alembic import op

revision = "0012_wellbeing_update"
down_revision = "0011_read_mode"
branch_labels = None
depends_on = None

S = "wellbeing"
SWITCHES = ("grades_allowed", "streak_shown", "reminder_allowed", "popups_allowed")


def upgrade() -> None:
    op.add_column("check_in", sa.Column("day", sa.Date(), nullable=True), schema=S)
    # the last check-in of each student's Cairo day keeps the day (ties: the larger id, so exactly one per day)
    op.execute(f"""
        UPDATE {S}.check_in AS c SET day = last.day
        FROM (
            SELECT DISTINCT ON (student_id, (submitted_at AT TIME ZONE 'Africa/Cairo')::date)
                   check_in_id, (submitted_at AT TIME ZONE 'Africa/Cairo')::date AS day
            FROM {S}.check_in
            ORDER BY student_id, (submitted_at AT TIME ZONE 'Africa/Cairo')::date, submitted_at DESC, check_in_id DESC
        ) AS last
        WHERE c.check_in_id = last.check_in_id
    """)
    op.create_index("ux_check_in_student_day", "check_in", ["student_id", "day"], unique=True, schema=S)

    for column in SWITCHES:  # off for everyone, also for students with saved choices
        op.add_column("consent_record", sa.Column(column, sa.Boolean(), nullable=False, server_default=sa.false()),
                      schema=S)

    op.create_table(
        "student_state",
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("core.student.user_id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("hello_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("streak_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminder_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("popups_asked_at", sa.DateTime(timezone=True), nullable=True),
        schema=S,
    )


def downgrade() -> None:
    op.drop_table("student_state", schema=S)
    for column in reversed(SWITCHES):
        op.drop_column("consent_record", column, schema=S)
    op.drop_index("ux_check_in_student_day", "check_in", schema=S)
    op.drop_column("check_in", "day", schema=S)
