"""Core schema: users, role rows, audit log and login sessions.

Revision ID: 0001_core
Revises:
Create Date: 2026-12-17
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_core"
down_revision = None
branch_labels = None
depends_on = None

ROLES = "'STUDENT', 'PROFESSOR', 'THERAPIST', 'SECURITY', 'CLINIC'"
WEBSITES = "'campus', 'safety'"


def _role_table(name: str, id_column: str) -> None:
    op.create_table(
        name,
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("core.user.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column(id_column, sa.String(40), nullable=False, unique=True),
        schema="core",
    )


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS core")

    op.create_table(
        "user",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"role IN ({ROLES})", name="ck_user_role"),
        sa.CheckConstraint("email = lower(email)", name="ck_user_email_lowercase"),
        schema="core",
    )

    _role_table("student", "student_id")
    _role_table("professor", "professor_id")
    _role_table("therapist", "therapist_id")
    _role_table("security_personnel", "staff_id")
    _role_table("clinic_staff", "staff_id")

    op.create_table(
        "audit_log",
        sa.Column("log_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("performed_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("core.user.user_id", ondelete="SET NULL"), nullable=True),
        sa.Column("entity_type", sa.String(60), nullable=True),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("details", postgresql.JSONB(), nullable=True),
        schema="core",
    )

    op.create_table(
        "auth_session",
        sa.Column("session_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("core.user.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("website", sa.String(20), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(f"role IN ({ROLES})", name="ck_auth_session_role"),
        sa.CheckConstraint(f"website IN ({WEBSITES})", name="ck_auth_session_website"),
        schema="core",
    )
    op.create_index("ix_auth_session_user_id", "auth_session", ["user_id"], schema="core")


def downgrade() -> None:
    op.drop_table("auth_session", schema="core")
    op.drop_table("audit_log", schema="core")
    for name in ("clinic_staff", "security_personnel", "therapist", "professor", "student"):
        op.drop_table(name, schema="core")
    op.drop_table("user", schema="core")
    op.execute("DROP SCHEMA IF EXISTS core")
