"""Demo users, one per role. Passwords come from .env, never from code.

Safe to run twice: a demo user that already exists is left unchanged.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core import service
from app.core.models import Role, User

# (role, name, email, role number, name of the password setting in .env)
DEMO_USERS = [
    (Role.STUDENT, "Demo Student", "student@campus.test", "S-DEMO-001", "demo_password_student"),
    (Role.PROFESSOR, "Demo Professor", "professor@campus.test", "P-DEMO-001", "demo_password_professor"),
    (Role.THERAPIST, "Demo Therapist", "therapist@campus.test", "T-DEMO-001", "demo_password_therapist"),
    (Role.SECURITY, "Demo Security", "security@campus.test", "SEC-DEMO-001", "demo_password_security"),
    (Role.CLINIC, "Demo Clinic", "clinic@campus.test", "CLN-DEMO-001", "demo_password_clinic"),
]


class MissingDemoPassword(Exception):
    pass


def seed_demo_users(db: Session, settings: Settings) -> list[str]:
    """Creates any missing demo users. Returns one line per user describing what happened.
    Checks every password first, so nothing is written if one is missing."""
    missing = [setting.upper() for *_, setting in DEMO_USERS if not getattr(settings, setting).strip()]
    if missing:
        raise MissingDemoPassword(
            "These demo passwords are missing from .env: " + ", ".join(missing)
            + ". Set them and run the seed script again. Nothing was created.")

    report = []
    for role, name, email, number, setting in DEMO_USERS:
        if db.scalar(select(User).where(User.email == email)):
            report.append(f"exists   {role.value:<10} {email}")
            continue
        service.create_user(db, name=name, email=email, password=getattr(settings, setting),
                            role=role, role_number=number)
        report.append(f"created  {role.value:<10} {email}")
    db.commit()
    return report


# For the demo only, and only for the local demo student: Joud's switches on, so the streak, the evening
# reminder and the pop-ups can be shown. Real students start with every switch off.
DEMO_STUDENT = "student@campus.test"
DEMO_SWITCHES = {"grades": True, "streak": True, "reminder": True, "popups": True,
                 "trends": True}  # the streak needs "Show my mood over time" too


def seed_demo_wellbeing(db: Session) -> str:
    from app.wellbeing import consent  # here, so the core seed does not load Well-being at import

    student = db.scalar(select(User).where(User.email == DEMO_STUDENT))
    if student is None:
        return "skipped  demo student's Joud switches (no demo student)"
    if all(consent.current(db, student.user_id)[name] for name in DEMO_SWITCHES):
        return "exists   demo student's Joud switches"
    consent.change(db, student.user_id, DEMO_SWITCHES)
    return "set      demo student's Joud switches"
