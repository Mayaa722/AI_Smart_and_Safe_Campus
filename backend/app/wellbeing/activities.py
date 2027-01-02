"""Joud's activities (update spec part C), kept next to the calming activities that already exist.

The three activities of fixed_texts.py (breathing, five senses, short walk) stay exactly as they are. This list adds
the new ones of texts/joud-activities.json. Every activity is "waiting for the therapist" while approved_by is empty;
the page shows them for the demo, and the report lists them. Nothing here is invented by the AI: the chat may only
name activities from this list (agent_support.txt).
"""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.wellbeing.bloom import fixed_texts
from app.wellbeing.models import CalmingActivity

NS = uuid.UUID("7f0a4a2e-52f3-4d1c-9f3c-6a1d2a9b0c11")
FEELINGS = ("panic", "anxious", "sleep", "low", "bored", "study")


def _id(key: str) -> uuid.UUID:
    return uuid.uuid5(NS, key)


# key: (kind, title, minutes, steps, feelings). kind tells the page how to show it.
NEW = {
    "lamps": ("game", "Light the lamps", 2, ["Tap the lamps in any order. There is no score and no clock."],
              ["panic", "bored", "study"]),
    "story": ("story", "A quiet story", 2, ["The lamp keeper"], ["sleep", "low"]),
    "worry": ("write", "Put the worry in a box", 3,
              ["Write the worry in a few words.", "Close the box. It waits here, and you can open it later."],
              ["anxious"]),
    "list": ("write", "Write tomorrow’s list", 3, ["Put it here, so your head can rest."], ["sleep"]),
    "words": ("words", "Slow word game", 3, ["Easy words, no winning."], ["sleep"]),
    "rather": ("rather", "Would you rather", 2, ["Two easy choices. There is no wrong answer."], ["bored"]),
    "hello": ("write", "Write a hello to a friend", 2, ["A few words to someone you like. You can send it later, or not."],
              ["bored"]),
    "memory": ("talk", "One good memory", 3, ["Tell Joud about one good moment, big or small."], ["low"]),
    "tiny": ("talk", "One tiny task", 2, ["Pick one small thing you can finish in two minutes."], ["low"]),
    "plan": ("plan", "One small plan", 5, ["Make the next step smaller, with your calendar."], ["anxious", "study"]),
    "dalil": ("dalil", "Ask Dalil", 5, ["Ask the Tutor about the part that is hard."], ["study"]),
}
IDS = {key: _id(key) for key in NEW}


def _fixed_rows() -> list[dict]:
    """The three fixed activities, with the feelings they fit."""
    fits = {"Slow breathing": (["panic"], "breathe", "breathe"), "Five senses": (["panic"], "steps", "senses"),
            "Short walk": (["anxious"], "steps", "walk")}
    rows = []
    for activity_id, a in fixed_texts.ACTIVITIES.items():
        feelings, kind, key = fits.get(a["title"], ([], "steps", None))
        rows.append({"activity_id": activity_id, "key": key, "kind": kind, "feelings": feelings, **a})
    return rows


def all_rows() -> list[dict]:
    rows = _fixed_rows()
    for key, (kind, title, minutes, steps, feelings) in NEW.items():
        rows.append({"activity_id": IDS[key], "key": key, "kind": kind, "title": title, "duration_minutes": minutes,
                     "steps": steps, "feelings": feelings})
    return rows


def copy_to_database(db: Session) -> None:
    """Adds the new activities to calming_activity and fills in kind and feelings. approved_by is never overwritten:
    the therapist's name stays once it is set."""
    for row in all_rows():
        current = db.get(CalmingActivity, row["activity_id"])
        if current is None:
            current = CalmingActivity(activity_id=row["activity_id"])
            db.add(current)
        current.title, current.steps, current.duration_minutes = row["title"], row["steps"], row["duration_minutes"]
        current.kind, current.feelings = row["kind"], row["feelings"]
    db.commit()


def listed(db: Session) -> list[dict]:
    """Every activity with who approved it (None: waiting for the therapist)."""
    approved = dict(db.execute(select(CalmingActivity.activity_id, CalmingActivity.approved_by)).all())
    return [{**{k: v for k, v in r.items() if k != "activity_id"}, "activity_id": str(r["activity_id"]),
             "approved_by": approved.get(r["activity_id"])} for r in all_rows()]


def visible(db: Session) -> list[dict]:
    """What students may see (Maya, 2027-01-02): with DEMO_MODE on, also the activities still waiting for the
    therapist; with it off, only those with approved_by set. The Activities page and the chat cards both use this."""
    return [a for a in listed(db) if settings.demo_mode or a["approved_by"]]


# Part C: the two or three activities Joud offers for each feeling, in this order
OFFERS = {
    "anxious": ("worry", "plan", "walk"),
    "sleep": ("story", "list", "words"),
    "low": ("memory", "story", "tiny"),
    "bored": ("lamps", "rather", "hello"),
    "study": ("plan", "dalil", "lamps"),
}


def offers(db: Session, feeling: str, helped: set[uuid.UUID]) -> list[dict]:
    """The cards for one feeling: only visible activities, what helped this student before first, at most three."""
    shown = {a["key"]: a for a in visible(db) if a.get("key")}
    chosen = [shown[k] for k in OFFERS.get(feeling, ()) if k in shown]
    chosen.sort(key=lambda a: uuid.UUID(a["activity_id"]) not in helped)  # stable: keeps the Part C order otherwise
    return [{**a, "helped_last": uuid.UUID(a["activity_id"]) in helped} for a in chosen[:3]]


# "One good memory", "One tiny task" and "One small plan" open a chat. Joud starts it with a fixed sentence, so the
# student is not left with an empty chat. Waiting for the therapist like every other sentence here.
OPENERS = {
    "memory": "Tell me about one good moment, big or small. I’m listening.",
    "tiny": "Let’s find one small thing you can finish in two minutes. What is on your mind?",
    "plan": "What is the next thing you need to do? We’ll make the first step smaller together.",
}
OPENER_IDS = {IDS[key]: key for key in OPENERS}


def known(activity_id: uuid.UUID) -> bool:
    return any(r["activity_id"] == activity_id for r in all_rows())
