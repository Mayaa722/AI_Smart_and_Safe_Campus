"""Login, logout, session checks, user creation and the audit log."""
import hmac
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.core import security
from app.core.models import (ROLE_TABLES, WEBSITE_ROLES, AuditLog, AuthSession, Role, User,
                             Website)

limiter = security.LoginLimiter(settings.login_max_failures, settings.login_window_minutes * 60)
TICKET_SECONDS = 3600


class LoginFailed(Exception):
    """Wrong email, wrong password, inactive user or wrong website: all look the same."""


class TooManyAttempts(Exception):
    pass


class SessionInvalid(Exception):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    """Emails are case-insensitive: we always store and compare them in lower case."""
    return email.strip().lower()


# ---------- audit log ----------

def audit(db: Session, action: str, performed_by: uuid.UUID | None = None,
          entity_type: str | None = None, entity_id: uuid.UUID | None = None,
          details: dict | None = None) -> None:
    """Adds one audit row. details must hold IDs and codes only, never passwords,
    tokens or private text. The caller commits."""
    db.add(AuditLog(action=action, performed_by=performed_by, entity_type=entity_type,
                    entity_id=entity_id, details=details))


# ---------- users ----------

def create_user(db: Session, *, name: str, email: str, password: str, role: Role,
                role_number: str, active: bool = True) -> User:
    """Creates the user and its one matching role row together. The caller commits."""
    user = User(name=name, email=normalize_email(email), password_hash=security.hash_password(password),
                role=role.value, active=active)
    db.add(user)
    db.flush()  # gives the user its user_id
    table, id_column = ROLE_TABLES[role]
    db.add(table(user_id=user.user_id, **{id_column: role_number}))
    return user


# ---------- login / logout ----------

def website_of(role: Role) -> Website:
    return next(website for website, roles in WEBSITE_ROLES.items() if role in roles)

def login(db: Session, *, email: str, password: str, website: Website | None, ip: str) -> tuple[str, User]:
    """Returns (session token, user). Raises LoginFailed or TooManyAttempts.
    website=None: the shared sign-in page. The role decides the website, so the session opens exactly what it
    would open after signing in on that website."""
    email = normalize_email(email)
    if limiter.is_blocked(email, ip):
        audit(db, "LOGIN_BLOCKED", details={"website": website.value if website else None, "ip": ip})
        db.commit()
        raise TooManyAttempts()

    user = db.scalar(select(User).where(User.email == email))
    # Always run one password check, even for an unknown email (same response time).
    password_ok = security.verify_password(password, user.password_hash if user else None)

    if website is None and user is not None:
        website = website_of(Role(user.role))

    reason = None
    if user is None:
        reason = "unknown_email"
    elif not password_ok:
        reason = "wrong_password"
    elif not user.active:
        reason = "inactive_user"
    elif Role(user.role) not in WEBSITE_ROLES[website]:
        reason = "wrong_website"

    if reason:
        limiter.record_failure(email, ip)
        # The reason is kept only in the audit log, never sent to the browser.
        audit(db, "LOGIN_FAILED", performed_by=user.user_id if user else None,
              details={"website": website.value if website else None, "ip": ip, "reason": reason})
        db.commit()
        raise LoginFailed()

    limiter.reset(email, ip)
    token, token_hash = security.new_session_token()
    started = now()
    session = AuthSession(token_hash=token_hash, user_id=user.user_id, role=user.role,
                          website=website.value, issued_at=started, last_activity_at=started)
    db.add(session)
    db.flush()
    audit(db, "LOGIN", performed_by=user.user_id, entity_type="auth_session",
          entity_id=session.session_id, details={"website": website.value, "ip": ip})
    db.commit()
    return token, user


def logout(db: Session, session: AuthSession) -> None:
    audit(db, "LOGOUT", performed_by=session.user_id, entity_type="auth_session",
          entity_id=session.session_id, details={"website": session.website})
    db.delete(session)
    db.commit()


def check_session(db: Session, token: str, touch: bool = True) -> AuthSession:
    """Finds the session for a token and keeps it alive.
    Ends it after 30 minutes without activity or 12 hours in total (both are settings).
    touch=False checks the session without counting it as user activity (used by
    WebSockets: an open socket is not activity)."""
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == security.hash_token(token)))
    return _still_valid(db, session, touch)


def watch_ticket(session: AuthSession, what: str) -> str:
    """A ticket for one file, because a <video> cannot send the token and the token must not be in an address.
    It opens nothing else, and ends after an hour or with the session (sign out, no activity)."""
    ends = int(now().timestamp()) + TICKET_SECONDS
    return f"{session.session_id}.{ends}.{_ticket_code(session, what, ends)}"


def check_watch_ticket(db: Session, ticket: str, what: str) -> AuthSession:
    try:
        session_id, ends, code = ticket.split(".")
        session = db.get(AuthSession, uuid.UUID(session_id))
        good = (session is not None and int(ends) > now().timestamp()
                and hmac.compare_digest(code.encode(), _ticket_code(session, what, int(ends)).encode()))
    except ValueError:
        good = False
    if not good:
        raise SessionInvalid()
    return _still_valid(db, session, touch=False)


def _ticket_code(session: AuthSession, what: str, ends: int) -> str:
    return hmac.new(session.token_hash.encode(), f"{what}|{ends}".encode(), "sha256").hexdigest()


def _still_valid(db: Session, session: AuthSession | None, touch: bool) -> AuthSession:
    if session is None:
        raise SessionInvalid()

    current = now()
    idle_too_long = current - session.last_activity_at > timedelta(minutes=settings.session_idle_minutes)
    too_old = current - session.issued_at > timedelta(hours=settings.session_max_hours)
    if idle_too_long or too_old or not session.user.active:
        audit(db, "SESSION_EXPIRED", performed_by=session.user_id, entity_type="auth_session",
              entity_id=session.session_id,
              details={"reason": "idle" if idle_too_long else "max_length" if too_old else "inactive_user"})
        db.delete(session)
        db.commit()
        raise SessionInvalid()

    if touch:
        session.last_activity_at = current
        try:
            db.commit()
            db.refresh(session)
        except (StaleDataError, InvalidRequestError):  # the user signed out while this request was starting
            db.rollback()
            raise SessionInvalid()
    return session

