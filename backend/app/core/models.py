"""Tables of the "core" schema: users, their role rows, the audit log and login sessions.

Names follow the ERDs and class diagrams in snake_case (e.g. passwordHash -> password_hash).
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, func)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

SCHEMA = "core"


class Role(str, enum.Enum):
    STUDENT = "STUDENT"
    PROFESSOR = "PROFESSOR"
    THERAPIST = "THERAPIST"
    SECURITY = "SECURITY"
    CLINIC = "CLINIC"


class Website(str, enum.Enum):
    CAMPUS = "campus"   # Website 1: Education + Well-being
    SAFETY = "safety"   # Website 2: Safety


# Which roles may sign in on which website. The server enforces this at login
# and again on every request.
WEBSITE_ROLES = {
    Website.CAMPUS: {Role.STUDENT, Role.PROFESSOR, Role.THERAPIST},
    Website.SAFETY: {Role.SECURITY, Role.CLINIC},
}

ROLE_VALUES = ", ".join(f"'{r.value}'" for r in Role)
WEBSITE_VALUES = ", ".join(f"'{w.value}'" for w in Website)


class User(Base):
    """USER in the ERDs. Exactly one role row (student, professor, ...) belongs to each user."""
    __tablename__ = "user"
    __table_args__ = (
        CheckConstraint(f"role IN ({ROLE_VALUES})", name="ck_user_role"),
        CheckConstraint("email = lower(email)", name="ck_user_email_lowercase"),
        {"schema": SCHEMA},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # one choice for all of Nexora, on every website
    theme: Mapped[str] = mapped_column(String(10), default="light", server_default="light")
    language: Mapped[str] = mapped_column(String(5), default="en", server_default="en")


def _user_fk():
    """Primary key of a role table, which is also a foreign key to user."""
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.user.user_id", ondelete="CASCADE"),
                         primary_key=True)


class Student(Base):
    __tablename__ = "student"
    __table_args__ = {"schema": SCHEMA}
    user_id: Mapped[uuid.UUID] = _user_fk()
    student_id: Mapped[str] = mapped_column(String(40), unique=True)
    user: Mapped[User] = relationship()


class Professor(Base):
    __tablename__ = "professor"
    __table_args__ = {"schema": SCHEMA}
    user_id: Mapped[uuid.UUID] = _user_fk()
    professor_id: Mapped[str] = mapped_column(String(40), unique=True)
    user: Mapped[User] = relationship()


class Therapist(Base):
    __tablename__ = "therapist"
    __table_args__ = {"schema": SCHEMA}
    user_id: Mapped[uuid.UUID] = _user_fk()
    therapist_id: Mapped[str] = mapped_column(String(40), unique=True)
    user: Mapped[User] = relationship()


class SecurityPersonnel(Base):
    __tablename__ = "security_personnel"
    __table_args__ = {"schema": SCHEMA}
    user_id: Mapped[uuid.UUID] = _user_fk()
    staff_id: Mapped[str] = mapped_column(String(40), unique=True)
    user: Mapped[User] = relationship()


class ClinicStaff(Base):
    __tablename__ = "clinic_staff"
    __table_args__ = {"schema": SCHEMA}
    user_id: Mapped[uuid.UUID] = _user_fk()
    staff_id: Mapped[str] = mapped_column(String(40), unique=True)
    user: Mapped[User] = relationship()


# role -> (role table, name of its own ID column)
ROLE_TABLES = {
    Role.STUDENT: (Student, "student_id"),
    Role.PROFESSOR: (Professor, "professor_id"),
    Role.THERAPIST: (Therapist, "therapist_id"),
    Role.SECURITY: (SecurityPersonnel, "staff_id"),
    Role.CLINIC: (ClinicStaff, "staff_id"),
}


class AuditLog(Base):
    """AUDITLOG in the Safety ERD (logId, action, timestamp, performedBy).
    entity_type, entity_id and details are additions. details holds IDs and codes only:
    never passwords, tokens, or any chat, journal, note or risk information."""
    __tablename__ = "audit_log"
    __table_args__ = {"schema": SCHEMA}

    log_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    action: Mapped[str] = mapped_column(String(60))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    performed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.user.user_id", ondelete="SET NULL"), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class AuthSession(Base):
    """AuthContext from class diagram CD-01 (userId, role, issuedAt), stored as a table.
    Added: website, last_activity_at, and token_hash (the token itself is never stored)."""
    __tablename__ = "auth_session"
    __table_args__ = (
        CheckConstraint(f"role IN ({ROLE_VALUES})", name="ck_auth_session_role"),
        CheckConstraint(f"website IN ({WEBSITE_VALUES})", name="ck_auth_session_website"),
        Index("ix_auth_session_user_id", "user_id"),
        {"schema": SCHEMA},
    )

    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{SCHEMA}.user.user_id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))
    website: Mapped[str] = mapped_column(String(20))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()
