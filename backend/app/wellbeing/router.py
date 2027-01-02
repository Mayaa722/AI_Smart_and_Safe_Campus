"""HTTP routes of the Well-being module (Website 1).

/wellbeing/student/...     consent, check-ins and the Bloom chat, only for the student themself
/wellbeing/therapist/...   alerts of students who share with the therapist

No other role has a route here. What a student types is never written to the server log.
"""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.dependencies import AuthContext, require
from app.core.models import Role, Website
from app.database import get_db
from app.database import SessionLocal
from app.wellbeing import activities, alerts, chats, consent, crypto, joud_around, streak
from app.wellbeing.bloom import fixed_texts, schedule_tools
from app.wellbeing.models import (ActivityFeedback, AlertStatus, CalmingActivity, DecisionType, JournalEntry, PopupShown,
                                  StudySchedule)

student_only = require(Website.CAMPUS, Role.STUDENT)
therapist_only = require(Website.CAMPUS, Role.THERAPIST)
student_router = APIRouter(prefix="/wellbeing/student", tags=["well-being: student"])
therapist_router = APIRouter(prefix="/wellbeing/therapist", tags=["well-being: therapist"])


def _clean(text: str) -> str:
    text = schedule_tools.strip_control_chars(text).strip()
    if not text:
        raise ValueError("The text is empty")
    return text


Text = Annotated[str, StringConstraints(max_length=4000), AfterValidator(_clean)]
Note = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_clean)]


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(consent.Refused)
    async def refused(_: Request, error: consent.Refused):
        return JSONResponse({"detail": str(error)}, status_code=error.status_code)

    @app.exception_handler(crypto.StorageNotReady)
    async def not_ready(_: Request, error: crypto.StorageNotReady):
        return JSONResponse({"detail": str(error)}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)


def signed_in_student(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)) -> chats.Who:
    """Also gives the database connection back, so it is free while Bloom waits for the AI."""
    who = chats.Who(auth.user.user_id, auth.session.session_id)
    db.commit()
    return who


Student = Annotated[chats.Who, Depends(signed_in_student)]
Therapist = Annotated[AuthContext, Depends(therapist_only)]
Db = Annotated[Session, Depends(get_db)]


# ---------- student: consent and check-ins ----------

class ConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis: StrictBool | None = None
    trends: StrictBool | None = None
    chat: StrictBool | None = None
    therapist: StrictBool | None = None
    academic: StrictBool | None = None
    grades: StrictBool | None = None
    streak: StrictBool | None = None
    reminder: StrictBool | None = None
    popups: StrictBool | None = None


class CheckInIn(BaseModel):
    mood: int = Field(ge=1, le=5, strict=True, description="1 = very low, 5 = very good")
    stress: int = Field(ge=1, le=5, strict=True, description="1 = very low, 5 = very high")


def _check_in(row) -> dict:
    return {"check_in_id": str(row.check_in_id), "mood": row.mood, "stress": row.stress,
            "submitted_at": row.submitted_at, "day": row.day and row.day.isoformat()}  # the Cairo day


@student_router.get("/consent")
def my_consent(who: Student, db: Db):
    return consent.current(db, who.student_id)


@student_router.put("/consent")
def change_consent(body: ConsentIn, who: Student, db: Db):
    """Send only the switches that change."""
    return consent.change(db, who.student_id, body.model_dump(exclude_none=True))


@student_router.post("/check-ins", status_code=status.HTTP_201_CREATED)
def add_check_in(body: CheckInIn, who: Student, db: Db):
    return _check_in(consent.add_check_in(db, who.student_id, body.mood, body.stress))


@student_router.get("/check-ins")
def my_check_ins(who: Student, db: Db, limit: int = Query(default=60, ge=1, le=365)):
    return [_check_in(row) for row in consent.check_ins(db, who.student_id, limit)]


@student_router.delete("/check-ins")
def delete_check_ins(who: Student, db: Db):
    return {"deleted": consent.delete_check_ins(db, who.student_id)}


@student_router.delete("/check-ins/{check_in_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_check_in(check_in_id: uuid.UUID, who: Student, db: Db):
    """Deletes the whole Cairo day of this check-in."""
    consent.delete_check_in(db, who.student_id, check_in_id)


@student_router.get("/state")
def my_state(who: Student, db: Db):
    """What Joud already showed or asked: the first visit, and the three questions that are asked only once."""
    return consent.state(db, who.student_id)


@student_router.post("/state/{name}")
def mark_state(name: Annotated[str, Path(pattern="^(hello|streak|reminder|popups)$")], who: Student, db: Db):
    return consent.mark(db, who.student_id, name)


@student_router.get("/streak")
def get_streak(who: Student, db: Db):
    """The streak and tonight's reminder, worked out from the saved days (update spec A3)."""
    return streak.streak(db, who.student_id)


@student_router.post("/streak/reminder/close", status_code=status.HTTP_204_NO_CONTENT)
def close_reminder(who: Student, db: Db):
    streak.close_reminder(db, who.student_id)


@student_router.delete("/data")
def delete_my_data(who: Student, db: Db):
    """"Delete my data": every check-in (also older hidden ones), every chat, and what Joud showed or asked.
    The consent choices stay: they are the record of what the student allowed."""
    check_ins = consent.delete_check_ins(db, who.student_id)
    chats_deleted = chats.delete_all(db, who)
    consent.delete_state(db, who.student_id)
    # My schedule lives only in memory with its chat (cleared above); these tables are for GRAD II and stay empty,
    # but nothing of this student may remain in them either.
    db.execute(delete(StudySchedule).where(StudySchedule.student_id == who.student_id))
    streak.delete_days(db, who.student_id)
    for table in (ActivityFeedback, PopupShown, JournalEntry):  # "Did this help?", closed pop-ups, kept writing
        db.execute(delete(table).where(table.student_id == who.student_id))
    db.commit()
    return {"check_ins": check_ins, "chats": chats_deleted}


# ---------- student: Bloom ----------

class MessageIn(BaseModel):
    text: Text
    client_now: str | None = Field(default=None, max_length=64,
                                   description="The student's local time, ISO 8601 with offset")


class ActivityIn(BaseModel):
    activity_id: uuid.UUID


@student_router.get("/help")
def help_options(who: Student):
    return {"help_options": fixed_texts.help_options()}


@student_router.get("/activities")
def list_activities(who: Student, db: Db, every: bool = False):
    """Without `every`: the three fixed activities, as before (the chat's activity buttons). With `every` (update part
    C): also Joud's new ones, with kind, feelings, approved_by (empty: still waiting for the therapist) and what helped
    this student last time. Waiting activities only while DEMO_MODE is on (activities.visible)."""
    if not every:
        return [fixed_texts.activity_view(activity_id) for activity_id in fixed_texts.ACTIVITIES]
    helped = set(db.scalars(select(ActivityFeedback.activity_id).where(
        ActivityFeedback.student_id == who.student_id, ActivityFeedback.answer == "YES")))
    return [{**a, "helped_last": uuid.UUID(a["activity_id"]) in helped} for a in activities.visible(db)]


class FeedbackIn(BaseModel):
    answer: Annotated[str, Field(pattern="^(YES|A_LITTLE|NOT_TODAY)$")]


@student_router.post("/activities/{activity_id}/feedback", status_code=status.HTTP_201_CREATED)
def activity_feedback(activity_id: uuid.UUID, body: FeedbackIn, who: Student, db: Db):
    """"Did this help?" Only the student's own answer, used to offer what helped before."""
    if not activities.known(activity_id):
        raise consent.Refused("Unknown activity", 404)
    if db.get(CalmingActivity, activity_id) is None:  # not copied yet (the app copies the list at start)
        activities.copy_to_database(db)
    db.add(ActivityFeedback(student_id=who.student_id, activity_id=activity_id, answer=body.answer))
    db.commit()
    return {"saved": True}


class JournalIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    kind: Annotated[str, Field(pattern="^(worry|list|hello)$")]


@student_router.post("/journal", status_code=status.HTTP_201_CREATED)
def keep_writing(body: JournalIn, who: Student, db: Db):
    """Writing the student chose to keep ("Put the worry in a box", tomorrow's list, a hello): encrypted like chats."""
    entry = JournalEntry(student_id=who.student_id, encrypted_text=f"{body.kind}\n{body.text}")
    db.add(entry)
    db.commit()
    return {"entry_id": str(entry.entry_id)}


@student_router.get("/journal")
def my_writing(who: Student, db: Db):
    rows = db.scalars(select(JournalEntry).where(JournalEntry.student_id == who.student_id)
                      .order_by(JournalEntry.created_at.desc())).all()
    out = []
    for r in rows:
        kind, _, text = r.encrypted_text.partition("\n")
        out.append({"entry_id": str(r.entry_id), "kind": kind, "text": text, "created_at": r.created_at})
    return out


@student_router.delete("/journal/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_writing(entry_id: uuid.UUID, who: Student, db: Db):
    if not db.execute(delete(JournalEntry).where(JournalEntry.entry_id == entry_id,
                                                 JournalEntry.student_id == who.student_id)).rowcount:
        raise consent.Refused("Not found", 404)
    db.commit()


# ---------- student: Joud around Nexora ----------

@student_router.get("/popup")
def get_popup(who: Student, db: Db,
              where: Annotated[str, Query(pattern="^(" + "|".join(sorted(joud_around.PLACES)) + ")$")] = "other",
              course: uuid.UUID | None = None, item: uuid.UUID | None = None,
              studied: Annotated[int, Query(ge=0, le=24 * 60)] = 0, timer: bool = False):
    """At most one pop-up for this page, or none. The server keeps every rule of spec B3."""
    return {"popup": joud_around.popup(db, who.student_id, where, course, item, studied, timer)}


class CloseIn(BaseModel):
    with_x: StrictBool = False


@student_router.post("/popup/{shown_id}/close", status_code=status.HTTP_204_NO_CONTENT)
def close_popup(shown_id: uuid.UUID, body: CloseIn, who: Student, db: Db):
    if not joud_around.close(db, who.student_id, shown_id, body.with_x):
        raise consent.Refused("Not found", 404)


@student_router.post("/chats", status_code=status.HTTP_201_CREATED)
def start_chat(who: Student, db: Db):
    return chats.start(db, who)


@student_router.get("/chats")
def my_chats(who: Student, db: Db):
    return chats.listed(db, who.student_id)


@student_router.delete("/chats")
def delete_chats(who: Student, db: Db):
    return {"deleted": chats.delete_all(db, who)}


@student_router.get("/chats/{conversation_id}")
def my_chat(conversation_id: uuid.UUID, who: Student, db: Db):
    return chats.view(chats.load(db, who, conversation_id))


@student_router.delete("/chats/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat(conversation_id: uuid.UUID, who: Student, db: Db):
    chats.delete_one(db, who, conversation_id)


@student_router.post("/chats/{conversation_id}/end", status_code=status.HTTP_204_NO_CONTENT)
def end_chat(conversation_id: uuid.UUID, who: Student, db: Db):
    chats.end(db, who, conversation_id)


@student_router.post("/chats/{conversation_id}/messages")
def send_message(conversation_id: uuid.UUID, body: MessageIn, who: Student):
    """kind: REPLY, HELP (a fixed help reply) or NO_REPLY (Bloom could not answer, send the message again)."""
    answer = chats.send(who, conversation_id, body.text, body.client_now)
    if answer.get("kind") != "NO_REPLY":
        with SessionLocal() as db:  # one message to Joud lights the day: only the date is kept
            streak.note_chat_day(db, who.student_id)
    return answer


@student_router.post("/chats/{conversation_id}/activity")
def show_activity(conversation_id: uuid.UUID, body: ActivityIn, who: Student):
    return chats.show_activity(who, conversation_id, body.activity_id)


@student_router.put("/chats/{conversation_id}/schedule")
def set_schedule(conversation_id: uuid.UUID, body: MessageIn, who: Student):
    """Classes and deadlines as free text. Used in this chat only and never saved."""
    return chats.set_schedule(who, conversation_id, body.text, body.client_now)


@student_router.delete("/chats/{conversation_id}/schedule", status_code=status.HTTP_204_NO_CONTENT)
def clear_schedule(conversation_id: uuid.UUID, who: Student):
    chats.clear_schedule(who, conversation_id)


# ---------- therapist ----------

class DecisionIn(BaseModel):
    type: DecisionType
    note: Note | None = None


@therapist_router.get("/alerts")
def alert_list(auth: Therapist, db: Db, status: AlertStatus | None = None):
    return alerts.listed(db, auth.user.user_id, status)


@therapist_router.get("/alerts/{alert_id}")
def open_alert(alert_id: uuid.UUID, auth: Therapist, db: Db):
    return alerts.opened(db, auth.user.user_id, alert_id)


@therapist_router.post("/alerts/{alert_id}/take")
def take_alert(alert_id: uuid.UUID, auth: Therapist, db: Db):
    return alerts.take(db, auth.user.user_id, alert_id)


@therapist_router.post("/alerts/{alert_id}/decision")
def decide_alert(alert_id: uuid.UUID, body: DecisionIn, auth: Therapist, db: Db):
    return alerts.decide(db, auth.user.user_id, alert_id, body.type, body.note)
