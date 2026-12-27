"""Nexora: draft assignments, several files per hand-in, questions answered in Nexora, private comments,
notifications, course pictures, light/dark and language per account, reject notes, and when a course was last opened.

Revision ID: 0010_nexora
Revises: 0009_course_management
Create Date: 2026-12-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010_nexora"
down_revision = "0009_course_management"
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
    op.add_column("user", sa.Column("theme", sa.String(10), server_default="light", nullable=False), schema="core")
    op.add_column("user", sa.Column("language", sa.String(5), server_default="en", nullable=False), schema="core")

    op.add_column("course", sa.Column("picture", sa.String(20), nullable=True), schema=S)
    op.add_column("course", sa.Column("picture_uri", sa.String(500), nullable=True), schema=S)
    op.add_column("course", sa.Column("picture_type", sa.String(50), nullable=True), schema=S)
    op.add_column("course_assignment", _time("last_opened_at", False), schema=S)
    op.add_column("enrollment", _time("last_opened_at", False), schema=S)
    op.add_column("generated_educational_content", sa.Column("review_note", sa.Text(), nullable=True), schema=S)

    # every assignment made before drafts existed was already shown to students
    op.add_column("grade_item", _time("shown_at", False), schema=S)
    op.execute(f"UPDATE {S}.grade_item SET shown_at = created_at")
    op.add_column("grade_item", sa.Column("hand_in", sa.String(20), server_default="FILE", nullable=False), schema=S)
    op.add_column("grade_item", sa.Column("review_from", sa.String(20), server_default="GRADES_SHOWN",
                                          nullable=False), schema=S)
    op.execute(f"UPDATE {S}.grade_item SET hand_in = 'ELSEWHERE' WHERE kind = 'EXAM'")
    op.create_check_constraint("ck_grade_item_hand_in", "grade_item", "hand_in IN ('FILE', 'QUESTIONS', 'ELSEWHERE')",
                               schema=S)
    op.create_check_constraint("ck_grade_item_review_from", "grade_item",
                               "review_from IN ('HANDED_IN', 'GRADED', 'GRADES_SHOWN')", schema=S)
    for name, kind in (("file_name", sa.String(255)), ("media_type", sa.String(100)), ("size_bytes", sa.BigInteger()),
                       ("storage_uri", sa.String(500))):
        op.add_column("grade_item", sa.Column(name, kind, nullable=True), schema=S)

    op.create_table(
        "submission_file", _id("file_id"), _fk("submission_id", f"{S}.submission.submission_id", "CASCADE"),
        sa.Column("file_name", sa.String(255), nullable=False), sa.Column("media_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_uri", sa.String(500), nullable=False), _time("added_at"), schema=S)
    op.create_index("ix_submission_file_submission_id", "submission_file", ["submission_id"], schema=S)
    op.execute(f"""INSERT INTO {S}.submission_file (file_id, submission_id, file_name, media_type, size_bytes,
                   storage_uri, added_at)
                   SELECT gen_random_uuid(), submission_id, file_name, media_type, size_bytes, storage_uri, submitted_at
                   FROM {S}.submission""")
    for name in ("file_name", "media_type", "size_bytes", "storage_uri"):
        op.drop_column("submission", name, schema=S)

    op.create_table(
        "item_question", _id("question_id"), _fk("item_id", f"{S}.grade_item.item_id", "CASCADE"),
        sa.Column("position", sa.Integer(), nullable=False), sa.Column("text", sa.Text(), nullable=False),
        sa.Column("options", JSONB(), nullable=False), sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("points", sa.Numeric(6, 2), nullable=False),
        sa.UniqueConstraint("item_id", "position", name="uq_item_question_position"),
        sa.CheckConstraint("points > 0", name="ck_item_question_points"), schema=S)
    op.create_table(
        "item_answer", _fk("submission_id", f"{S}.submission.submission_id", "CASCADE", primary_key=True),
        _fk("question_id", f"{S}.item_question.question_id", "CASCADE", primary_key=True),
        sa.Column("chosen", sa.Integer(), nullable=False), schema=S)

    op.create_table(
        "item_comment", _id("comment_id"), _fk("item_id", f"{S}.grade_item.item_id", "CASCADE"),
        _fk("student_id", "core.student.user_id", "CASCADE"), _fk("author_id", "core.user.user_id", "CASCADE"),
        sa.Column("text", sa.Text(), nullable=False), _time("created_at"), schema=S)
    op.create_index("ix_item_comment_thread", "item_comment", ["item_id", "student_id", "created_at"], schema=S)

    op.create_table(
        "notification", _id("notification_id"), _fk("user_id", "core.user.user_id", "CASCADE"),
        sa.Column("kind", sa.String(30), nullable=False), sa.Column("title", sa.String(300), nullable=False),
        sa.Column("link", JSONB(), nullable=False), sa.Column("key", sa.String(120), nullable=True),
        sa.Column("count", sa.Integer(), server_default="1", nullable=False), _time("created_at"),
        _time("read_at", False), schema=S)
    op.create_index("ix_notification_user", "notification", ["user_id", "created_at"], schema=S)
    op.create_index("uq_notification_key", "notification", ["user_id", "key"], unique=True, schema=S,
                    postgresql_where=sa.text("key IS NOT NULL"))


def downgrade() -> None:
    op.drop_table("notification", schema=S)
    op.drop_table("item_comment", schema=S)
    op.drop_table("item_answer", schema=S)
    op.drop_table("item_question", schema=S)
    for name, kind in (("file_name", sa.String(255)), ("media_type", sa.String(100)), ("size_bytes", sa.BigInteger()),
                       ("storage_uri", sa.String(500))):
        op.add_column("submission", sa.Column(name, kind, nullable=True), schema=S)
    # the first file of each hand-in goes back; a hand-in without files cannot exist before this revision
    op.execute(f"""UPDATE {S}.submission s SET file_name = f.file_name, media_type = f.media_type,
                   size_bytes = f.size_bytes, storage_uri = f.storage_uri
                   FROM (SELECT DISTINCT ON (submission_id) * FROM {S}.submission_file
                         ORDER BY submission_id, added_at) f WHERE f.submission_id = s.submission_id""")
    op.execute(f"DELETE FROM {S}.submission WHERE file_name IS NULL")
    for name in ("file_name", "media_type", "size_bytes", "storage_uri"):
        op.alter_column("submission", name, nullable=False, schema=S)
    op.drop_table("submission_file", schema=S)
    for name in ("file_name", "media_type", "size_bytes", "storage_uri", "review_from", "hand_in", "shown_at"):
        op.drop_column("grade_item", name, schema=S)
    op.drop_column("generated_educational_content", "review_note", schema=S)
    op.drop_column("enrollment", "last_opened_at", schema=S)
    op.drop_column("course_assignment", "last_opened_at", schema=S)
    for name in ("picture_type", "picture_uri", "picture"):
        op.drop_column("course", name, schema=S)
    op.drop_column("user", "language", schema="core")
    op.drop_column("user", "theme", schema="core")
