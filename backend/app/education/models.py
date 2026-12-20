"""Tables of the "education" schema: courses, lectures, AI content, quizzes, tutor chats, grades and assignments.

Names follow the Education class diagram in snake_case. Slide chunks and embeddings are not here:
they live in the search service (ChromaDB).
"""
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric,
                        String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

SCHEMA = "education"


class EnrollmentStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    DROPPED = "DROPPED"


class ItemKind(str, enum.Enum):
    EXAM = "EXAM"
    ASSIGNMENT = "ASSIGNMENT"


class MaterialStatus(str, enum.Enum):
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class ContentType(str, enum.Enum):
    SUMMARY = "SUMMARY"
    EXPLANATION = "EXPLANATION"


class ContentStatus(str, enum.Enum):
    """Content that fails the AI checks is never saved, so the first status is VALIDATED."""
    VALIDATED = "VALIDATED"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"


class QuizMode(str, enum.Enum):
    SELF_PRACTICE = "SELF_PRACTICE"
    LIVE_CLASS = "LIVE_CLASS"   # GRAD II


class QuizStatus(str, enum.Enum):
    DRAFT = "DRAFT"         # live quizzes, GRAD II
    APPROVED = "APPROVED"   # live quizzes, GRAD II
    READY = "READY"         # practice quizzes


class AttemptStatus(str, enum.Enum):
    IN_PROGRESS = "IN_PROGRESS"
    SUBMITTED = "SUBMITTED"


class TutorMode(str, enum.Enum):
    DIRECT = "DIRECT"
    HINT = "HINT"
    SOCRATIC = "SOCRATIC"
    PRACTICE = "PRACTICE"


class Sender(str, enum.Enum):
    STUDENT = "STUDENT"
    TUTOR = "TUTOR"


def _one_of(column: str, enum_class, name: str) -> CheckConstraint:
    values = ", ".join(f"'{m.value}'" for m in enum_class)
    return CheckConstraint(f"{column} IN ({values})", name=name)


def _id():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _fk(target: str, ondelete: str | None = None, **kwargs):
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), **kwargs)


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- courses ----------

class Course(Base):
    __tablename__ = "course"
    __table_args__ = {"schema": SCHEMA}
    course_id: Mapped[uuid.UUID] = _id()
    code: Mapped[str] = mapped_column(String(30), unique=True)
    title: Mapped[str] = mapped_column(String(200))


class CourseAssignment(Base):
    """Professor "teaches" Course (many-to-many)."""
    __tablename__ = "course_assignment"
    __table_args__ = {"schema": SCHEMA}
    course_id: Mapped[uuid.UUID] = _fk("education.course.course_id", "CASCADE", primary_key=True)
    professor_id: Mapped[uuid.UUID] = _fk("core.professor.user_id", "CASCADE", primary_key=True)


class Enrollment(Base):
    __tablename__ = "enrollment"
    __table_args__ = (
        UniqueConstraint("student_id", "course_id", name="uq_enrollment_student_course"),
        _one_of("status", EnrollmentStatus, "ck_enrollment_status"),
        {"schema": SCHEMA},
    )
    enrollment_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _fk("core.student.user_id", "CASCADE")
    course_id: Mapped[uuid.UUID] = _fk("education.course.course_id", "CASCADE")
    enrolled_at: Mapped[datetime] = _now()
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", server_default="ACTIVE")


class Participant(Base):
    """One line of a course's student list, with the grades. Only an ACTIVE Enrollment gives access to the course.

    student_id is empty while the student has no account. It is filled in when an account has the same student
    number AND the same email."""
    __tablename__ = "participant"
    __table_args__ = (
        UniqueConstraint("course_id", "student_number", name="uq_participant_number"),
        Index("uq_participant_email", "course_id", "email", unique=True, postgresql_where=text("removed_at IS NULL")),
        Index("ix_participant_student_id", "student_id"),
        {"schema": SCHEMA},
    )
    participant_id: Mapped[uuid.UUID] = _id()
    course_id: Mapped[uuid.UUID] = _fk("education.course.course_id", "CASCADE")
    student_id: Mapped[uuid.UUID | None] = _fk("core.student.user_id", "SET NULL", nullable=True)
    student_number: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    added_at: Mapped[datetime] = _now()
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Announcement(Base):
    __tablename__ = "announcement"
    __table_args__ = (Index("ix_announcement_course_id", "course_id", "posted_at"), {"schema": SCHEMA})
    announcement_id: Mapped[uuid.UUID] = _id()
    course_id: Mapped[uuid.UUID] = _fk("education.course.course_id", "CASCADE")
    posted_by: Mapped[uuid.UUID] = _fk("core.professor.user_id", "CASCADE")
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime] = _now()


# ---------- exams, assignments and grades ----------

class GradeItem(Base):
    """One column of the gradebook: an exam or an assignment. Students see the item, and its grades once published."""
    __tablename__ = "grade_item"
    __table_args__ = (
        _one_of("kind", ItemKind, "ck_grade_item_kind"),
        CheckConstraint("max_score > 0", name="ck_grade_item_max_score"),
        Index("ix_grade_item_course_id", "course_id"),
        {"schema": SCHEMA},
    )
    item_id: Mapped[uuid.UUID] = _id()
    course_id: Mapped[uuid.UUID] = _fk("education.course.course_id", "CASCADE")
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # day of an exam
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # the grades
    created_at: Mapped[datetime] = _now()


class Grade(Base):
    __tablename__ = "grade"
    __table_args__ = (CheckConstraint("score >= 0", name="ck_grade_score"), {"schema": SCHEMA})
    item_id: Mapped[uuid.UUID] = _fk("education.grade_item.item_id", "CASCADE", primary_key=True)
    participant_id: Mapped[uuid.UUID] = _fk("education.participant.participant_id", "CASCADE", primary_key=True)
    score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    feedback: Mapped[str] = mapped_column(Text, default="", server_default="")
    updated_at: Mapped[datetime] = _now()


class Submission(Base):
    """The file a student handed in. Handing in again replaces it."""
    __tablename__ = "submission"
    __table_args__ = (UniqueConstraint("item_id", "student_id", name="uq_submission_student"), {"schema": SCHEMA})
    submission_id: Mapped[uuid.UUID] = _id()
    item_id: Mapped[uuid.UUID] = _fk("education.grade_item.item_id", "CASCADE")
    student_id: Mapped[uuid.UUID] = _fk("core.student.user_id", "CASCADE")
    file_name: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_uri: Mapped[str] = mapped_column(String(500))
    submitted_at: Mapped[datetime] = _now()


# ---------- lectures ----------

class Lecture(Base):
    """A lecture of a course, or a student's own study file: then owner_id is that student, there is no course,
    and nobody else can reach it."""
    __tablename__ = "lecture"
    __table_args__ = (
        UniqueConstraint("course_id", "sequence", name="uq_lecture_course_sequence"),
        CheckConstraint("(course_id IS NULL) <> (owner_id IS NULL)", name="ck_lecture_course_or_owner"),
        Index("ix_lecture_owner_id", "owner_id"),
        {"schema": SCHEMA},
    )
    lecture_id: Mapped[uuid.UUID] = _id()
    course_id: Mapped[uuid.UUID | None] = _fk("education.course.course_id", "CASCADE", nullable=True)
    owner_id: Mapped[uuid.UUID | None] = _fk("core.student.user_id", "CASCADE", nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    sequence: Mapped[int] = mapped_column(Integer)
    # set = "deleted" by the professor: students cannot open it, nothing is lost, and it can be restored
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LectureMaterial(Base):
    """An uploaded file. A READY material is also the SourceSnapshot of the class diagram."""
    __tablename__ = "lecture_material"
    __table_args__ = (
        _one_of("status", MaterialStatus, "ck_lecture_material_status"),
        Index("ix_lecture_material_lecture_id", "lecture_id"),
        {"schema": SCHEMA},
    )
    material_id: Mapped[uuid.UUID] = _id()
    lecture_id: Mapped[uuid.UUID] = _fk("education.lecture.lecture_id", "CASCADE")
    # empty for a student's own file: the student is the owner of the lecture
    uploaded_by: Mapped[uuid.UUID | None] = _fk("core.professor.user_id", nullable=True)
    file_name: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_uri: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="UPLOADED", server_default="UPLOADED")
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_at: Mapped[datetime] = _now()


class LectureConcept(Base):
    __tablename__ = "lecture_concept"
    __table_args__ = (
        UniqueConstraint("lecture_id", "name", name="uq_lecture_concept_name"),
        {"schema": SCHEMA},
    )
    concept_id: Mapped[uuid.UUID] = _id()
    lecture_id: Mapped[uuid.UUID] = _fk("education.lecture.lecture_id", "CASCADE")
    name: Mapped[str] = mapped_column(String(200))
    definition: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB)


class GeneratedEducationalContent(Base):
    """A summary or a topic explanation. body: {"title", "text", ...}; citations: slide ids."""
    __tablename__ = "generated_educational_content"
    __table_args__ = (
        UniqueConstraint("lecture_id", "content_type", "version", name="uq_content_version"),
        _one_of("content_type", ContentType, "ck_content_type"),
        _one_of("status", ContentStatus, "ck_content_status"),
        CheckConstraint("status <> 'PUBLISHED' OR (reviewed_by IS NOT NULL AND published_at IS NOT NULL)",
                        name="ck_content_published_is_reviewed"),
        {"schema": SCHEMA},
    )
    content_id: Mapped[uuid.UUID] = _id()
    lecture_id: Mapped[uuid.UUID] = _fk("education.lecture.lecture_id", "CASCADE")
    material_id: Mapped[uuid.UUID] = _fk("education.lecture_material.material_id")
    content_type: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    body: Mapped[dict] = mapped_column(JSONB)
    citations: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="VALIDATED", server_default="VALIDATED")
    created_at: Mapped[datetime] = _now()
    reviewed_by: Mapped[uuid.UUID | None] = _fk("core.professor.user_id", nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------- quizzes ----------

class Quiz(Base):
    __tablename__ = "quiz"
    __table_args__ = (
        _one_of("mode", QuizMode, "ck_quiz_mode"),
        _one_of("status", QuizStatus, "ck_quiz_status"),
        Index("ix_quiz_created_by", "created_by"),
        {"schema": SCHEMA},
    )
    quiz_id: Mapped[uuid.UUID] = _id()
    lecture_id: Mapped[uuid.UUID] = _fk("education.lecture.lecture_id", "CASCADE")
    material_id: Mapped[uuid.UUID] = _fk("education.lecture_material.material_id")
    mode: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    difficulty: Mapped[str | None] = mapped_column(String(20), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    frozen: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_by: Mapped[uuid.UUID] = _fk("core.user.user_id", "CASCADE")
    created_at: Mapped[datetime] = _now()
    questions: Mapped[list["QuizQuestion"]] = relationship(order_by="QuizQuestion.position")


class QuizQuestion(Base):
    """Has no link to its answer key on purpose: code that shows questions cannot reach the key by accident."""
    __tablename__ = "quiz_question"
    __table_args__ = (
        UniqueConstraint("quiz_id", "position", name="uq_quiz_question_position"),
        CheckConstraint("question_type IN ('MULTIPLE_CHOICE')", name="ck_quiz_question_type"),
        {"schema": SCHEMA},
    )
    question_id: Mapped[uuid.UUID] = _id()
    quiz_id: Mapped[uuid.UUID] = _fk("education.quiz.quiz_id", "CASCADE")
    concept_id: Mapped[uuid.UUID | None] = _fk("education.lecture_concept.concept_id", "SET NULL", nullable=True)
    position: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(Text)
    question_type: Mapped[str] = mapped_column(String(30), default="MULTIPLE_CHOICE")
    points: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    citations: Mapped[list] = mapped_column(JSONB)
    options: Mapped[list["AnswerOption"]] = relationship(order_by="AnswerOption.position")


class AnswerOption(Base):
    __tablename__ = "answer_option"
    __table_args__ = (
        UniqueConstraint("question_id", "position", name="uq_answer_option_position"),
        {"schema": SCHEMA},
    )
    option_id: Mapped[uuid.UUID] = _id()
    question_id: Mapped[uuid.UUID] = _fk("education.quiz_question.question_id", "CASCADE")
    text: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)


class AnswerKey(Base):
    """SERVER ONLY. Read in one place: when a submitted attempt is graded or reviewed."""
    __tablename__ = "answer_key"
    __table_args__ = {"schema": SCHEMA}
    question_id: Mapped[uuid.UUID] = _fk("education.quiz_question.question_id", "CASCADE", primary_key=True)
    correct_option_id: Mapped[uuid.UUID] = _fk("education.answer_option.option_id", "CASCADE")
    explanation: Mapped[str] = mapped_column(Text)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempt"
    __table_args__ = (
        _one_of("status", AttemptStatus, "ck_quiz_attempt_status"),
        Index("ix_quiz_attempt_student_id", "student_id"),
        {"schema": SCHEMA},
    )
    attempt_id: Mapped[uuid.UUID] = _id()
    quiz_id: Mapped[uuid.UUID] = _fk("education.quiz.quiz_id", "CASCADE")
    student_id: Mapped[uuid.UUID] = _fk("core.student.user_id", "CASCADE")
    status: Mapped[str] = mapped_column(String(20), default="IN_PROGRESS", server_default="IN_PROGRESS")
    started_at: Mapped[datetime] = _now()
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quiz_version: Mapped[int] = mapped_column(Integer)


class StudentAnswer(Base):
    __tablename__ = "student_answer"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id", name="uq_student_answer_question"),
        {"schema": SCHEMA},
    )
    answer_id: Mapped[uuid.UUID] = _id()
    attempt_id: Mapped[uuid.UUID] = _fk("education.quiz_attempt.attempt_id", "CASCADE")
    question_id: Mapped[uuid.UUID] = _fk("education.quiz_question.question_id", "CASCADE")
    selected_option_id: Mapped[uuid.UUID] = _fk("education.answer_option.option_id", "CASCADE")


class QuestionEvaluation(Base):
    __tablename__ = "question_evaluation"
    __table_args__ = {"schema": SCHEMA}
    answer_id: Mapped[uuid.UUID] = _fk("education.student_answer.answer_id", "CASCADE", primary_key=True)
    awarded_points: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    correct: Mapped[bool] = mapped_column(Boolean)
    explanation: Mapped[str] = mapped_column(Text)


class AssessmentResult(Base):
    __tablename__ = "assessment_result"
    __table_args__ = {"schema": SCHEMA}
    result_id: Mapped[uuid.UUID] = _id()
    attempt_id: Mapped[uuid.UUID] = _fk("education.quiz_attempt.attempt_id", "CASCADE", unique=True)
    score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    evaluated_at: Mapped[datetime] = _now()


# ---------- tutor (private to the student) ----------

class TutorSession(Base):
    __tablename__ = "tutor_session"
    __table_args__ = (
        _one_of("mode", TutorMode, "ck_tutor_session_mode"),
        Index("ix_tutor_session_student_id", "student_id"),
        {"schema": SCHEMA},
    )
    session_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _fk("core.student.user_id", "CASCADE")
    lecture_id: Mapped[uuid.UUID] = _fk("education.lecture.lecture_id", "CASCADE")
    mode: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = _now()


class TutorMessage(Base):
    __tablename__ = "tutor_message"
    __table_args__ = (
        _one_of("sender", Sender, "ck_tutor_message_sender"),
        Index("ix_tutor_message_session_id", "session_id", "sent_at"),
        {"schema": SCHEMA},
    )
    message_id: Mapped[uuid.UUID] = _id()
    session_id: Mapped[uuid.UUID] = _fk("education.tutor_session.session_id", "CASCADE")
    sender: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
