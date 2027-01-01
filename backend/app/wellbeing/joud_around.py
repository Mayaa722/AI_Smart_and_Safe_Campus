"""Joud around Nexora (update spec part B): which pop-up, if any, the student's Education page may show now.

The server decides and counts, so the rules hold on every page and every device:
- Only with "Joud's pop-ups around Nexora" on. Off means none, also not the one after an emergency.
- Never during a quiz, in read mode, on the Tutor, during a timer round, or while an emergency is on.
- One at a time, at most two a day, shared with Dalil's notes; the one after an emergency does not count.
  Closed twice in one day: quiet until tomorrow.
- Order: emergency over, very low check-in yesterday, low grade, then the rest; Dalil's notes after Joud's
  (update spec E1: one speaks at a time; after a low grade Dalil is quiet, see app/education/dalil_notes.py).
- Grades and due dates are read only with "Let Joud notice my grades and due dates" on, only to choose the
  message, and never copied: a pop-up is saved by its key (which item, which day), never with a grade.
- The words are on the page, from the approved list; the server sends only which one.
"""
import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import limits
from app.core.cairo_time import cairo, cairo_day
from app.core.service import now
from app.education import dalil_notes
from app.education.models import (Enrollment, EnrollmentStatus, Grade, GradeItem, HandIn, ItemKind, Participant,
                                  Submission)
from app.safety.models import Alert, AlertDelivery, Incident, IncidentStatus
from app.wellbeing import consent, streak
from app.wellbeing.models import CheckIn, PopupShown, StudentState

QUIET_PLACES = {"quiz", "read", "tutor"}  # and a timer round, and an emergency
PLACES = {"home", "course", "lecture", "grades", "assignment", "calendar", "progress", "material", "other"} | QUIET_PLACES
# the approved pop-ups (texts/joud-popups.json), with the switch each one needs
NEEDS = {"emergency_over": None, "very_low_yesterday": "reminder", "low_grade": "grades", "streak_ends": "reminder",
         "missed_check_in": "reminder", "deadlines_close": "grades", "missed_deadline": "grades",
         "exam_tomorrow": "grades", "good_news": "grades", "long_study": None, "awake_late": None,
         "back_after_week": None}
NOT_COUNTED = {"emergency_over"}
VERY_LOW = 1


# ---------- what is happening ----------

def emergency_on(db: Session, user_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(func.count()).select_from(AlertDelivery).join(Alert).join(Incident).where(
        AlertDelivery.user_id == user_id, Incident.status != IncidentStatus.CLOSED.value)))


def _emergencies_over(db: Session, user_id: uuid.UUID, moment: datetime) -> list[uuid.UUID]:
    """Incidents whose alert this student got (an alert is only sent after Security confirmed it) and that Security
    closed in the last two hours. Never a false alarm: a dismissed detection never sends an alert."""
    rows = db.scalars(select(Incident.incident_id).join(Alert).join(AlertDelivery).where(
        AlertDelivery.user_id == user_id, Incident.status == IncidentStatus.CLOSED.value,
        Incident.closed_at >= moment - timedelta(hours=2)).distinct())
    return list(rows)


def _check_in_on(db: Session, student_id: uuid.UUID, day) -> CheckIn | None:
    return db.scalar(select(CheckIn).where(CheckIn.student_id == student_id, CheckIn.day == day))


def _items(db: Session, student_id: uuid.UUID):
    """The shown grade items of the student's active courses."""
    return (select(GradeItem)
            .join(Enrollment, and_(Enrollment.course_id == GradeItem.course_id, Enrollment.student_id == student_id,
                                   Enrollment.status == EnrollmentStatus.ACTIVE.value))
            .where(GradeItem.shown_at.is_not(None)))


def _handed_in(db: Session, student_id: uuid.UUID) -> set[uuid.UUID]:
    return set(db.scalars(select(Submission.item_id).where(Submission.student_id == student_id)))


def _grades_in(db: Session, student_id: uuid.UUID, course_id: uuid.UUID | None):
    """(item_id, share of the maximum) of grades the professor has shown. A missing grade is not a low grade."""
    if course_id is None:
        return []
    rows = db.execute(
        select(GradeItem.item_id, Grade.score, GradeItem.max_score)
        .join(Grade, Grade.item_id == GradeItem.item_id)
        .join(Participant, and_(Participant.participant_id == Grade.participant_id,
                                Participant.student_id == student_id, Participant.removed_at.is_(None)))
        .where(GradeItem.course_id == course_id, GradeItem.published_at.is_not(None), GradeItem.shown_at.is_not(None))
        .order_by(GradeItem.published_at.desc()))
    return [(item_id, float(score) / float(top)) for item_id, score, top in rows]


def _candidates(db: Session, student_id: uuid.UUID, moment: datetime, where: str, course_id, item_id,
                studied: int, switches: dict) -> list[tuple[str, str, dict]]:
    """Every pop-up that fits now, as (id, key, extra), in the order of spec B3."""
    local, today = cairo(moment), cairo_day(moment)
    found: list[tuple[str, str, dict]] = []
    for incident in _emergencies_over(db, student_id, moment):
        found.append(("emergency_over", f"emergency_over:{incident}", {}))

    quiet_reminders = streak.alert_open(db, student_id)  # no reminder while a safety alert is open
    checked_in = _check_in_on(db, student_id, today) is not None
    yesterday = _check_in_on(db, student_id, today - timedelta(days=1))
    if switches["reminder"] and not quiet_reminders and not checked_in and yesterday and yesterday.mood == VERY_LOW:
        found.append(("very_low_yesterday", f"very_low_yesterday:{today}", {}))

    grades = switches["grades"]
    if grades and where == "grades":
        for item, share in _grades_in(db, student_id, course_id):
            if share < limits.LOW_GRADE_SHARE:
                found.append(("low_grade", f"low_grade:{item}", {}))
    if switches["reminder"] and not quiet_reminders and not checked_in:
        light = streak.streak(db, student_id, moment)
        if light.get("shown") and light.get("state") == "ends" and local.hour >= limits.ENDS_HOUR:
            found.append(("streak_ends", f"streak_ends:{today}", {"days": light["days"]}))
        elif local.hour >= limits.MISSED_CHECK_IN_HOUR:
            found.append(("missed_check_in", f"missed_check_in:{today}", {}))
    if grades:
        items = db.scalars(_items(db, student_id)).all()
        done = _handed_in(db, student_id)
        asked = [i for i in items if i.kind == ItemKind.ASSIGNMENT.value and i.hand_in != HandIn.ELSEWHERE.value
                 and i.item_id not in done and i.due_at is not None]
        soon = [i for i in asked if moment <= i.due_at <= moment + timedelta(days=limits.DEADLINES_WITHIN_DAYS)]
        if len(soon) >= limits.DEADLINES_CLOSE:
            found.append(("deadlines_close", f"deadlines_close:{today}", {}))
        for i in asked:
            if moment - timedelta(days=14) <= i.due_at < moment:
                found.append(("missed_deadline", f"missed_deadline:{i.item_id}", {}))
                break
        if local.hour >= limits.EXAM_EVENING_HOUR:
            for i in items:
                if i.kind == ItemKind.EXAM.value and i.due_at and cairo_day(i.due_at) == today + timedelta(days=1):
                    found.append(("exam_tomorrow", f"exam_tomorrow:{i.item_id}", {}))
                    break
        if where == "grades":
            for item, share in _grades_in(db, student_id, course_id):
                if share >= limits.GOOD_GRADE_SHARE:
                    found.append(("good_news", f"good_news:{item}", {}))
                    break
        if where == "assignment" and item_id and item_id in done:
            handed = db.scalar(select(Submission.submitted_at).where(
                Submission.item_id == item_id, Submission.student_id == student_id))
            if handed and handed >= moment - timedelta(days=1):
                found.append(("good_news", f"handed_in:{item_id}", {}))
    if studied >= limits.LONG_STUDY_MINUTES:
        found.append(("long_study", f"long_study:{today}", {}))
    if limits.AWAKE_LATE_FROM_HOUR <= local.hour < limits.AWAKE_LATE_UNTIL_HOUR:
        found.append(("awake_late", f"awake_late:{today}", {}))
    row = db.get(StudentState, student_id)
    if row and row.last_seen_on and row.last_seen_on <= today - timedelta(days=limits.AWAY_DAYS):
        found.append(("back_after_week", f"back_after_week:{today}", {}))
    return found


# ---------- the daily limit, shared with Dalil ----------

def shown_today(db: Session, student_id: uuid.UUID, day) -> tuple[int, int]:
    """(pop-ups and notes that count, closed with the x) today."""
    counted = db.scalar(select(func.count()).select_from(PopupShown).where(
        PopupShown.student_id == student_id, PopupShown.day == day, PopupShown.counts.is_(True)))
    closed = db.scalar(select(func.count()).select_from(PopupShown).where(
        PopupShown.student_id == student_id, PopupShown.day == day, PopupShown.closed_at.is_not(None)))
    return counted or 0, closed or 0


def may_show(db: Session, student_id: uuid.UUID, day, counts: bool = True) -> bool:
    counted, closed = shown_today(db, student_id, day)
    if closed >= limits.CLOSED_TIMES_TO_BE_QUIET:
        return False
    return not counts or counted < limits.POPUPS_A_DAY


def record(db: Session, student_id: uuid.UUID, key: str, source: str, counts: bool, moment: datetime) -> uuid.UUID | None:
    """Saves that it was shown. None when this key was already shown (each one once)."""
    shown_id = db.scalar(insert(PopupShown).values(
        shown_id=uuid.uuid4(), student_id=student_id, day=cairo_day(moment), key=key[:120], source=source,
        counts=counts, shown_at=moment).on_conflict_do_nothing().returning(PopupShown.shown_id))
    return shown_id


def _remember_visit(db: Session, student_id: uuid.UUID, today) -> None:
    db.execute(insert(StudentState).values(student_id=student_id, last_seen_on=today).on_conflict_do_update(
        index_elements=[StudentState.student_id], set_={"last_seen_on": today}))


# ---------- the call ----------

def popup(db: Session, student_id: uuid.UUID, where: str, course_id: uuid.UUID | None = None,
          item_id: uuid.UUID | None = None, studied: int = 0, timer: bool = False,
          moment: datetime | None = None) -> dict | None:
    moment = moment or now()
    switches = consent.current(db, student_id)
    if not switches["popups"]:
        return None
    today = cairo_day(moment)
    try:
        if where in QUIET_PLACES or timer or emergency_on(db, student_id):
            return None
        if timer or where in QUIET_PLACES:
            return None
        for popup_id, key, extra in _candidates(db, student_id, moment, where, course_id, item_id,
                                                0 if timer else studied, switches):
            if popup_id == "long_study" and timer:
                continue
            counts = popup_id not in NOT_COUNTED
            if not may_show(db, student_id, today, counts):
                continue
            shown_id = record(db, student_id, key, "joud", counts, moment)
            if shown_id is None:
                continue  # each one once
            return {"shown_id": str(shown_id), "id": popup_id, **extra}
        # Dalil's small notes: the same switch, quiet places and limit of two a day
        seen = db.get(StudentState, student_id)
        first_visit = seen is None or seen.last_seen_on is None or seen.last_seen_on < today
        for note_id, key, extra in dalil_notes.candidates(db, student_id, moment, first_visit):
            if not may_show(db, student_id, today, True):
                break
            shown_id = record(db, student_id, key, "dalil", True, moment)
            if shown_id is None:
                continue  # each one once
            return {"shown_id": str(shown_id), "id": note_id, "source": "dalil", **extra}
        return None
    finally:
        _remember_visit(db, student_id, today)
        db.commit()


def close(db: Session, student_id: uuid.UUID, shown_id: uuid.UUID, with_x: bool, moment: datetime | None = None) -> bool:
    """with_x: closed with the x (two of those a day and Joud is quiet). A button answer is not a close."""
    if not with_x:
        return db.get(PopupShown, shown_id) is not None
    done = db.execute(update(PopupShown).where(
        PopupShown.shown_id == shown_id, PopupShown.student_id == student_id, PopupShown.closed_at.is_(None))
        .values(closed_at=moment or now())).rowcount
    db.commit()
    return bool(done)
