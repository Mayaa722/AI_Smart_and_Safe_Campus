"""The streak (update spec A3), worked out each time from the saved days: no number is kept that could go wrong.

A day is lit by a check-in or by one message to Joud. Any mood counts. One missed day only dims the light; two
missed days in a row put it out and the count starts again. The day after a very low check-in is not a missed day:
the light waits, and Joud says no word about the streak.

Nothing is shown while a safety alert for the student is open, and the student is not told why.
"""
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import limits
from app.core.cairo_time import cairo, cairo_day
from app.core.service import now
from app.wellbeing import consent
from app.wellbeing.models import AlertStatus, ChatDay, CheckIn, StudentState, WellbeingAlert

VERY_LOW = 1
DAY = timedelta(days=1)


def _on(switches: dict[str, bool]) -> bool:
    """The streak also needs "Show my mood over time"."""
    return switches["streak"] and switches["trends"]


def alert_open(db: Session, student_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(exists().where(
        WellbeingAlert.student_id == student_id,
        WellbeingAlert.status.in_([AlertStatus.OPEN.value, AlertStatus.IN_REVIEW.value])))))


def note_chat_day(db: Session, student_id: uuid.UUID, moment: datetime | None = None) -> None:
    """One message to Joud lights the day. Only the date is saved, and only while the streak is on."""
    if not _on(consent.current(db, student_id)):
        return
    db.execute(insert(ChatDay).values(student_id=student_id, day=cairo_day(moment or now())).on_conflict_do_nothing())
    db.commit()


def _days(db: Session, student_id: uuid.UUID) -> tuple[set[date], set[date]]:
    """(lit days, very low days). Check-ins without a day are older extra rows and do not count."""
    rows = db.execute(select(CheckIn.day, CheckIn.mood).where(
        CheckIn.student_id == student_id, CheckIn.day.is_not(None))).all()
    lit = {d for d, _ in rows} | set(db.scalars(select(ChatDay.day).where(ChatDay.student_id == student_id)))
    return lit, {d for d, mood in rows if mood == VERY_LOW}


def work_out(lit: set[date], very_low: set[date], moment: datetime) -> dict:
    """The state of the light at a moment. Pure, so the rules can be tested day by day."""
    local = cairo(moment)
    today = local.date()
    waits = lambda d: d not in lit and (d - DAY) in very_low  # noqa: E731

    # walk back from yesterday: lit days join the run, a waiting day is neutral, two misses in a row end it
    days, misses_in_a_row, missed_yesterday = int(today in lit), 0, False
    day = today - DAY
    first = min(lit, default=today)
    while day >= first:
        if day in lit:
            days += 1
            misses_in_a_row = 0
        elif not waits(day):
            misses_in_a_row += 1
            if day == today - DAY:
                missed_yesterday = True
            if misses_in_a_row >= limits.MISSED_DAYS_TO_GO_OUT:
                break
        day -= DAY

    week = [{"day": (today - DAY * i).isoformat(), "lit": (today - DAY * i) in lit} for i in range(6, -1, -1)]
    if today in lit:
        # back: the first light after it went out (there were lights before the break)
        back = days == 1 and any(d < today for d in lit)
        return {"state": "good", "days": days, "back": back, "week": week}
    if days == 0:
        return {"state": "out" if lit else "none", "days": 0, "back": False, "week": week}
    if waits(today):
        return {"state": "care", "days": days, "back": False, "week": week}
    if missed_yesterday:
        state = "ends" if local.hour >= limits.ENDS_HOUR else "dim"
    else:
        state = "dim" if local.hour >= limits.DIM_HOUR else "waiting"
    return {"state": state, "days": days, "back": False, "week": week}


def reminder_of(result: dict, moment: datetime) -> dict | None:
    """The one evening reminder of the day: about 7 PM when it gets dim (or the gentle word after a very low day),
    about 8 PM on the last evening."""
    hour = cairo(moment).hour
    if result["state"] == "ends" and hour >= limits.ENDS_HOUR:
        return {"kind": "ends", "at": f"{limits.ENDS_HOUR:02d}:00"}
    if result["state"] in ("dim", "care") and hour >= limits.DIM_HOUR:
        return {"kind": result["state"], "at": f"{limits.DIM_HOUR:02d}:00"}
    return None


def streak(db: Session, student_id: uuid.UUID, moment: datetime | None = None) -> dict:
    """What the student's pages may show. "shown" is false when the switches are off or an alert is open."""
    moment = moment or now()
    switches = consent.current(db, student_id)
    if not _on(switches) or alert_open(db, student_id):
        return {"shown": False, "reminder": None}
    lit, very_low = _days(db, student_id)
    result = work_out(lit, very_low, moment)
    reminder = reminder_of(result, moment) if switches["reminder"] else None
    if reminder:
        row = db.get(StudentState, student_id)
        if row and row.reminder_closed_on == cairo_day(moment):
            reminder = None  # at most one a day: closed today means gone until tomorrow
    return {"shown": True, **result, "reminder": reminder}


def close_reminder(db: Session, student_id: uuid.UUID, moment: datetime | None = None) -> None:
    day = cairo_day(moment or now())
    db.execute(insert(StudentState).values(student_id=student_id, reminder_closed_on=day).on_conflict_do_update(
        index_elements=[StudentState.student_id], set_={"reminder_closed_on": day}))
    db.commit()


def delete_days(db: Session, student_id: uuid.UUID) -> int:
    return db.execute(delete(ChatDay).where(ChatDay.student_id == student_id)).rowcount
