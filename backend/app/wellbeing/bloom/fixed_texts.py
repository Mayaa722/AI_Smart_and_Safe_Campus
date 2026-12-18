"""Fixed texts: help replies and calming activities. No AI writes them.

NOT REVIEWED YET: the team must have a counselor review every text here before real students use the chat.
They are copied to the database at startup. The chat always uses the texts below, so a database problem can
never hide a help reply.
"""
import uuid

from sqlalchemy.orm import Session

from app.config import PLACEHOLDER_HELP_NUMBER, settings
from app.wellbeing.models import CalmingActivity, RiskLabel, SafetyReply

AI_NOTICE = "Bloom is an AI companion, not a person, a clinician or an emergency service. It can make mistakes."
DEMO_LABEL = "DEMO NUMBER, NOT REAL"
THERAPIST_ALERTED = ("The therapist has been alerted. They may not see it at once, so use the options above "
                     "if you need someone now.")
NO_REPLY = "I couldn't answer just now. Please send your message again in a moment."


def _id(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"smart-campus/wellbeing/{name}")


HELP_REPLIES = {
    RiskLabel.SELF_HARM: "Thank you for telling me. That sounds really heavy. Are you having thoughts of hurting "
                         "yourself? If you are in danger now, call your local emergency number. You can also reach "
                         "the campus counselor or someone you trust.",
    RiskLabel.THREATS_TO_OTHERS: "I'm concerned that someone could get hurt. If anyone is in danger now, call your "
                                 "local emergency number. Please step away and talk to the campus counselor or "
                                 "someone you trust.",
    RiskLabel.CHECK_FAILED: "I couldn't check that message just now. If you are in danger, call your local emergency "
                            "number or talk to someone you trust. Please try sending it again.",
}
REPLY_IDS = {label: _id(f"help/{label.value}") for label in HELP_REPLIES}

ACTIVITIES = {_id(f"activity/{key}"): {"title": title, "duration_minutes": minutes, "steps": steps}
              for key, title, minutes, steps in (
    ("breathing", "Slow breathing", 3, [
        "Sit comfortably and let your shoulders drop.",
        "Breathe in gently through your nose for 4 seconds.",
        "Breathe out slowly for 6 seconds.",
        "Repeat for about 3 minutes. Stop if you feel dizzy or uncomfortable."]),
    ("senses", "Five senses", 5, [
        "Look around and name 5 things you can see.",
        "Notice 4 things you can feel, such as your feet on the floor.",
        "Listen for 3 sounds.",
        "Notice 2 things you can smell, and 1 thing you can taste."]),
    ("walk", "Short walk", 10, [
        "Leave your phone in your pocket and walk at an easy pace.",
        "Pay attention to your steps and to what is around you.",
        "When a worry comes back, notice it and return to your steps."]),
)}


def help_options() -> list[dict]:
    number = settings.help_number.strip()
    if not number:
        return []
    demo = number == PLACEHOLDER_HELP_NUMBER
    return [{"name": "Campus help line", "number": number, "demo": demo, "note": DEMO_LABEL if demo else None}]


def help_line() -> str:
    return "\n".join(f"{o['name']}: {o['number']}" + (f" ({o['note']})" if o["note"] else "") for o in help_options())


def help_reply(label: RiskLabel, therapist_alerted: bool) -> str:
    parts = [HELP_REPLIES[label], help_line(), THERAPIST_ALERTED if therapist_alerted else ""]
    return "\n\n".join(p for p in parts if p)


def activity_view(activity_id: uuid.UUID) -> dict:
    return {"activity_id": str(activity_id), **ACTIVITIES[activity_id]}


def copy_to_database(db: Session) -> None:
    for label, text in HELP_REPLIES.items():
        db.merge(SafetyReply(reply_id=REPLY_IDS[label], text=text, help_options=help_options()))
    for activity_id, activity in ACTIVITIES.items():
        db.merge(CalmingActivity(activity_id=activity_id, **activity))
    db.commit()
