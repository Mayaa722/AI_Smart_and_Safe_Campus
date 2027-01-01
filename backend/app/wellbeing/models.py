"""Tables of the "wellbeing" schema: consent, Bloom chats, check-ins, journals, trends and therapist alerts.

Names follow the Well-being ERD in snake_case. Risk information is kept only here, never in the audit log.
GRAD II, tables only for now: study_schedule, study_task, journal_entry, wellbeing_trend.
"""
import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String,
                        Text, UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.wellbeing.crypto import EncryptedText

SCHEMA = "wellbeing"


class Sender(str, enum.Enum):
    STUDENT = "STUDENT"
    BLOOM = "BLOOM"


class RiskLabel(str, enum.Enum):
    """What the risk check said about one student message."""
    SAFE = "SAFE"
    SELF_HARM = "SELF_HARM"
    THREATS_TO_OTHERS = "THREATS_TO_OTHERS"
    CHECK_FAILED = "CHECK_FAILED"  # never treated as safe


class Agent(str, enum.Enum):
    SUPPORT = "SUPPORT"
    PLANNING = "PLANNING"


class AlertType(str, enum.Enum):
    CRISIS = "CRISIS"
    SUSTAINED_DECLINE = "SUSTAINED_DECLINE"  # GRAD II


class AlertStatus(str, enum.Enum):
    OPEN = "OPEN"
    IN_REVIEW = "IN_REVIEW"
    CLOSED = "CLOSED"


class DecisionType(str, enum.Enum):
    FOLLOW_UP = "FOLLOW_UP"
    NO_ACTION = "NO_ACTION"


class TrendStatus(str, enum.Enum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    STABLE = "STABLE"
    SUSTAINED_DECLINE = "SUSTAINED_DECLINE"


def _one_of(column: str, enum_class, name: str) -> CheckConstraint:
    values = ", ".join(f"'{m.value}'" for m in enum_class)
    return CheckConstraint(f"{column} IN ({values})", name=name)


def _id():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _fk(target: str, ondelete: str | None = None, **kwargs):
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), **kwargs)


def _student(**kwargs):
    return _fk("core.student.user_id", "CASCADE", **kwargs)


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _off():
    return mapped_column(Boolean, default=False, server_default="false")


# ---------- consent ----------

class ConsentRecord(Base):
    """One row per change. The newest row is the current permission, older rows are the history."""
    __tablename__ = "consent_record"
    __table_args__ = (Index("ix_consent_record_student", "student_id", "updated_at"), {"schema": SCHEMA})
    consent_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    analysis_allowed: Mapped[bool] = _off()
    tracking_allowed: Mapped[bool] = _off()
    chat_history_allowed: Mapped[bool] = _off()
    therapist_access_allowed: Mapped[bool] = _off()
    academic_sharing_allowed: Mapped[bool] = _off()
    # update spec A3, B, C: used only by Joud, all off at first
    grades_allowed: Mapped[bool] = _off()  # "Let Joud notice my grades and due dates"
    streak_shown: Mapped[bool] = _off()  # "Show my streak" (needs "Show my mood over time")
    reminder_allowed: Mapped[bool] = _off()  # "Evening reminder from Joud"
    popups_allowed: Mapped[bool] = _off()  # "Joud's pop-ups around Nexora"
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudentState(Base):
    """What Joud already showed or asked this student, saved with the account so nothing is asked twice."""
    __tablename__ = "student_state"
    __table_args__ = {"schema": SCHEMA}
    student_id: Mapped[uuid.UUID] = _student(primary_key=True)
    hello_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the first-visit animation
    streak_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # "keep a light for each day?"
    reminder_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # "a small reminder?"
    popups_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # "may I say a small word here?"
    reminder_closed_on: Mapped[date | None] = mapped_column(Date)  # the Cairo day the student closed Joud's reminder
    last_seen_on: Mapped[date | None] = mapped_column(Date)  # the last Cairo day on Nexora, for "back after a week"


class ChatDay(Base):
    """A day the student wrote to Joud, for the streak. Only the Cairo date is kept: never the text, never the time.
    Saved only while "Show my streak" and "Show my mood over time" are on."""
    __tablename__ = "chat_day"
    __table_args__ = {"schema": SCHEMA}
    student_id: Mapped[uuid.UUID] = _student(primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)


# ---------- chat ----------

class SafetyReply(Base):
    """The fixed help replies. The texts are in bloom/fixed_texts.py and are copied here at startup."""
    __tablename__ = "safety_reply"
    __table_args__ = {"schema": SCHEMA}
    reply_id: Mapped[uuid.UUID] = _id()
    text: Mapped[str] = mapped_column(Text)
    help_options: Mapped[list] = mapped_column(JSONB)
    reviewed_by: Mapped[str | None] = mapped_column(String(120))  # empty = no counselor has reviewed it yet


class CalmingActivity(Base):
    __tablename__ = "calming_activity"
    __table_args__ = {"schema": SCHEMA}
    activity_id: Mapped[uuid.UUID] = _id()
    title: Mapped[str] = mapped_column(String(80))
    steps: Mapped[list] = mapped_column(JSONB)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    # part 4 (update spec C): how it is shown, which feelings it is for, and who approved the words (empty: waiting
    # for the therapist)
    kind: Mapped[str | None] = mapped_column(String(20))
    feelings: Mapped[list | None] = mapped_column(JSONB)
    approved_by: Mapped[str | None] = mapped_column(String(120))


class ActivityFeedback(Base):
    """"Did this help?" after an activity (update spec C). Only the student sees it."""
    __tablename__ = "activity_feedback"
    __table_args__ = (
        CheckConstraint("answer IN ('YES', 'A_LITTLE', 'NOT_TODAY')", name="ck_activity_feedback_answer"),
        Index("ix_activity_feedback_student", "student_id", "answered_at"),
        {"schema": SCHEMA},
    )
    feedback_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    activity_id: Mapped[uuid.UUID] = _fk(f"{SCHEMA}.calming_activity.activity_id", "CASCADE")
    answer: Mapped[str] = mapped_column(String(10))
    answered_at: Mapped[datetime] = _now()


class PopupShown(Base):
    """A pop-up from Joud or a note from Dalil that was shown (update spec B1, E1), for the shared limit of two a day.
    Only a key, never a grade, a course or a mood."""
    __tablename__ = "popup_shown"
    __table_args__ = (
        UniqueConstraint("student_id", "key", name="uq_popup_shown_key"),
        CheckConstraint("source IN ('joud', 'dalil')", name="ck_popup_shown_source"),
        Index("ix_popup_shown_day", "student_id", "day"),
        {"schema": SCHEMA},
    )
    shown_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    day: Mapped[date] = mapped_column(Date)
    key: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(10))
    counts: Mapped[bool] = mapped_column(Boolean)
    shown_at: Mapped[datetime] = _now()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    __tablename__ = "conversation"
    __table_args__ = (Index("ix_conversation_student_id", "student_id"), {"schema": SCHEMA})
    conversation_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    started_at: Mapped[datetime] = _now()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    context_summary_encrypted: Mapped[str | None] = mapped_column(EncryptedText)
    summary_through_no: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Message(Base):
    """A weak entity, as in the ERD: its key is the conversation plus its number."""
    __tablename__ = "message"
    __table_args__ = (
        _one_of("sender", Sender, "ck_message_sender"), _one_of("risk_label", RiskLabel, "ck_message_risk_label"),
        _one_of("agent", Agent, "ck_message_agent"),
        CheckConstraint("risk_level BETWEEN 0 AND 3", name="ck_message_risk_level"),
        CheckConstraint("risk_label <> 'CHECK_FAILED' OR risk_level IS NULL", name="ck_message_failed_check_has_no_level"),
        {"schema": SCHEMA})
    conversation_id: Mapped[uuid.UUID] = _fk(f"{SCHEMA}.conversation.conversation_id", "CASCADE", primary_key=True)
    message_no: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    sender: Mapped[str] = mapped_column(String(10))
    encrypted_text: Mapped[str] = mapped_column(EncryptedText)
    sent_at: Mapped[datetime] = _now()
    risk_level: Mapped[int | None] = mapped_column(SmallInteger)  # 0 or 3 from a chat message; 1 and 2 need trends
    risk_label: Mapped[str | None] = mapped_column(String(20))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))  # the risk model gives none
    safety_reply_id: Mapped[uuid.UUID | None] = _fk(f"{SCHEMA}.safety_reply.reply_id")
    activity_id: Mapped[uuid.UUID | None] = _fk(f"{SCHEMA}.calming_activity.activity_id")
    agent: Mapped[str | None] = mapped_column(String(10))


# ---------- GRAD II: study schedule and journal (tables only) ----------

class StudySchedule(Base):
    __tablename__ = "study_schedule"
    __table_args__ = {"schema": SCHEMA}
    schedule_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    created_at: Mapped[datetime] = _now()


class StudyTask(Base):
    __tablename__ = "study_task"
    __table_args__ = {"schema": SCHEMA}
    schedule_id: Mapped[uuid.UUID] = _fk(f"{SCHEMA}.study_schedule.schedule_id", "CASCADE", primary_key=True)
    task_no: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String(80))
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(20))
    weekday: Mapped[str | None] = mapped_column(String(3))
    start_time: Mapped[str | None] = mapped_column(String(5))


class JournalEntry(Base):
    __tablename__ = "journal_entry"
    __table_args__ = (Index("ix_journal_entry_student_id", "student_id"), {"schema": SCHEMA})
    entry_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    encrypted_text: Mapped[str] = mapped_column(EncryptedText)
    created_at: Mapped[datetime] = _now()


# ---------- check-ins and trends ----------

class CheckIn(Base):
    __tablename__ = "check_in"
    __table_args__ = (
        CheckConstraint("mood BETWEEN 1 AND 5", name="ck_check_in_mood"),
        CheckConstraint("stress BETWEEN 1 AND 5", name="ck_check_in_stress"),
        Index("ix_check_in_student", "student_id", "submitted_at"),
        # one check-in a day in Cairo time; older extra rows of a day keep day = NULL and are not shown
        Index("ux_check_in_student_day", "student_id", "day", unique=True), {"schema": SCHEMA})
    check_in_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    mood: Mapped[int] = mapped_column(SmallInteger)
    stress: Mapped[int] = mapped_column(SmallInteger)
    submitted_at: Mapped[datetime] = _now()
    day: Mapped[date | None] = mapped_column(Date, nullable=True)  # the Cairo day; NULL = an older extra row of a day


class WellbeingTrend(Base):
    """GRAD II: table only."""
    __tablename__ = "wellbeing_trend"
    __table_args__ = (_one_of("status", TrendStatus, "ck_wellbeing_trend_status"), {"schema": SCHEMA})
    trend_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student(unique=True)
    baseline_mood: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    baseline_stress: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    status: Mapped[str] = mapped_column(String(20), default=TrendStatus.INSUFFICIENT_DATA.value,
                                        server_default="INSUFFICIENT_DATA")
    updated_at: Mapped[datetime] = _now()


# ---------- therapist ----------

class WellbeingAlert(Base):
    """SustainedDeclineAlert in the diagrams, renamed because it also holds crisis alerts."""
    __tablename__ = "wellbeing_alert"
    __table_args__ = (
        _one_of("alert_type", AlertType, "ck_wellbeing_alert_type"),
        _one_of("status", AlertStatus, "ck_wellbeing_alert_status"),
        CheckConstraint("(alert_type = 'CRISIS' AND risk_level = 3) OR "
                        "(alert_type = 'SUSTAINED_DECLINE' AND risk_level = 2 AND trend_id IS NOT NULL)",
                        name="ck_wellbeing_alert_level"),
        Index("ix_wellbeing_alert_student_id", "student_id"), {"schema": SCHEMA})
    alert_id: Mapped[uuid.UUID] = _id()
    student_id: Mapped[uuid.UUID] = _student()
    trend_id: Mapped[uuid.UUID | None] = _fk(f"{SCHEMA}.wellbeing_trend.trend_id")
    therapist_id: Mapped[uuid.UUID | None] = _fk("core.therapist.user_id", "SET NULL")
    alert_type: Mapped[str] = mapped_column(String(20))
    risk_level: Mapped[int] = mapped_column(SmallInteger)
    summary_encrypted: Mapped[str] = mapped_column(EncryptedText)
    status: Mapped[str] = mapped_column(String(20), default=AlertStatus.OPEN.value, server_default="OPEN")
    created_at: Mapped[datetime] = _now()


class TherapistDecision(Base):
    __tablename__ = "therapist_decision"
    __table_args__ = (_one_of("type", DecisionType, "ck_therapist_decision_type"), {"schema": SCHEMA})
    decision_id: Mapped[uuid.UUID] = _id()
    alert_id: Mapped[uuid.UUID] = _fk(f"{SCHEMA}.wellbeing_alert.alert_id", "CASCADE", unique=True)
    therapist_id: Mapped[uuid.UUID | None] = _fk("core.therapist.user_id", "SET NULL")
    type: Mapped[str] = mapped_column(String(20))
    note_encrypted: Mapped[str | None] = mapped_column(EncryptedText)
    decided_at: Mapped[datetime] = _now()
