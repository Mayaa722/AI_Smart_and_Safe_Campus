"""Fixes of 2027-01-02: the activity cards in Joud's chat (chosen by code from a fixed word list), the rule for
waiting activities, and the three activities that open a chat with a fixed sentence."""
import uuid

import pytest

from app.config import settings
from app.core.models import Role
from app.wellbeing import activities, chats, feeling_words
from app.wellbeing.models import CalmingActivity
from tests.test_wellbeing import ME, RISKY, Caller, FakeBloom, bloom  # noqa: F401


@pytest.fixture
def student(client, signed_in, db):
    activities.copy_to_database(db)
    return Caller(client, *signed_in(Role.STUDENT))


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", True)


# ---------- the word list ----------

@pytest.mark.parametrize("message, feeling", [
    ("I can't sleep. My head won't stop.", "sleep"),
    ("I can’t sleep", "sleep"),
    ("مش عارف أنام", "sleep"),
    ("مش عارفة أنام", "sleep"),
    ("مش عارفة انام خالص", "sleep"),
    ("I'm so anxious about tomorrow", "anxious"),
    ("أنا قلقان", "anxious"),
    ("أنا قلقانة", "anxious"),
    ("I feel sad", "low"),
    ("حزين", "low"),
    ("حزينة النهارده", "low"),
    ("I'm bored", "bored"),
    ("زهقان", "bored"),
    ("زهقانة", "bored"),
    ("I feel lonely today", "bored"),
    ("The exam is on Sunday", "study"),
    ("امتحان بكرة", "study"),
    ("I'm panicking", "panic"),
    ("I can't breathe", "panic"),
])
def test_a_named_feeling_is_found(message, feeling):
    assert feeling_words.feeling_of(message) == feeling


@pytest.mark.parametrize("message", [
    "calm down", "sit down please", "I'm not sad", "not really sad", "I am not anxious", "مش قلقان", "مش قلقانة",
    "مش حزينة", "boredom is a word", "leave me alone", "hello", "I had a good day", "",
])
def test_whole_words_only_and_a_not_cancels_it(message):
    assert feeling_words.feeling_of(message) is None


def test_the_list_waits_for_the_therapist():
    assert feeling_words.APPROVED_BY is None and set(feeling_words.WORDS) == {"panic", *activities.OFFERS}


# ---------- which activities students see ----------

def test_waiting_activities_are_shown_only_in_demo_mode(student, db, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    assert student.call("GET", f"{ME}/activities?every=true") == []
    walk = next(a["activity_id"] for a in activities.all_rows() if a.get("key") == "walk")
    db.get(CalmingActivity, walk).approved_by = "Dr. Therapist"
    db.commit()
    try:
        shown = student.call("GET", f"{ME}/activities?every=true")
        assert [a["key"] for a in shown] == ["walk"] and shown[0]["approved_by"] == "Dr. Therapist"
        monkeypatch.setattr(settings, "demo_mode", True)
        assert len(student.call("GET", f"{ME}/activities?every=true")) == len(activities.all_rows())
    finally:  # the list is shared by every test: nobody approved anything
        db.rollback()
        db.get(CalmingActivity, walk).approved_by = None
        db.commit()


def test_the_short_walk_and_study_have_keys_for_the_page(demo, student):
    keys = {a.get("key") for a in student.call("GET", f"{ME}/activities?every=true")}
    assert {"walk", "breathe", "senses", "plan", "dalil", "lamps"} <= keys


# ---------- the cards in the chat ----------

def test_cards_for_a_named_feeling_with_what_helped_first(demo, student):
    story = next(a for a in activities.all_rows() if a.get("key") == "list")
    student.call("POST", f"{ME}/activities/{story['activity_id']}/feedback", {"answer": "YES"}, 201)
    chat = student.start()
    answer = student.say(chat, "I can't sleep. My head won't stop.")
    assert answer["kind"] == "REPLY" and answer["reply"] == "Bloom answers I can't sleep. My head won't stop."
    assert [a["key"] for a in answer["activities"]] == ["list", "story", "words"]
    assert [a["helped_last"] for a in answer["activities"]] == [True, False, False]


def test_no_cards_without_a_named_feeling_or_in_demo_off(student, monkeypatch, demo):
    chat = student.start()
    assert "activities" not in student.say(chat, "Tell me something nice")
    monkeypatch.setattr(settings, "demo_mode", False)  # nothing approved yet: nothing to show
    monkeypatch.setattr(settings, "help_number", "16000")  # without demo mode the chat needs a confirmed number
    other = student.start()
    assert "activities" not in student.say(other, "I can't sleep")


def test_at_most_once_every_three_replies_and_never_the_same_feeling_twice_in_a_row(demo, student):
    chat = student.start()
    assert student.say(chat, "I can't sleep")["activities"]
    assert "activities" not in student.say(chat, "I'm so anxious")  # only one reply later
    assert "activities" not in student.say(chat, "I'm so anxious")  # two
    assert "activities" not in student.say(chat, "still can't sleep")  # three, but the same feeling as last time
    assert [a["key"] for a in student.say(chat, "and I'm anxious")["activities"]] == ["worry", "plan", "walk"]


def test_never_after_a_safety_reply_for_the_rest_of_the_chat(demo, student, bloom):
    chat = student.start()
    help_reply = student.say(chat, RISKY)
    assert help_reply["kind"] == "HELP" and "activities" not in help_reply and "calm" not in help_reply
    for words in ("I can't sleep", "I'm bored", "I'm panicking", "I'm so anxious"):
        answer = student.say(chat, words)
        assert "activities" not in answer and "calm" not in answer
    assert "risk_check" in bloom.tasks()  # the risk check still ran on every message


def test_panic_words_give_only_the_button_to_im_here_with_you(demo, student):
    answer = student.say(student.start(), "I'm panicking and my heart is racing")
    assert answer.get("calm") is True and "activities" not in answer


def test_the_risk_check_and_the_reply_do_not_change(demo, student, bloom):
    answer = student.say(student.start(), "I can't sleep")
    assert bloom.tasks()[0] == "risk_check" and bloom.tasks()[-1] == "reply_support"  # as before: risk check first
    assert answer["reply"] == "Bloom answers I can't sleep"
    assert bloom.calls[-1]["message"] == "I can't sleep"  # the AI gets the message as before, not the cards


# ---------- a chat that Joud starts with a fixed sentence ----------

@pytest.mark.parametrize("key", ["memory", "tiny", "plan"])
def test_joud_starts_the_chat_with_the_fixed_sentence(demo, student, bloom, key):
    student.allow(chat=True)
    chat = student.start()
    answer = student.call("POST", f"{ME}/chats/{chat}/activity", {"activity_id": str(activities.IDS[key])})
    assert answer["kind"] == "ACTIVITY" and answer["reply"] == activities.OPENERS[key] and bloom.calls == []
    assert student.read(chat)["messages"] == [{**student.read(chat)["messages"][0], "sender": "BLOOM",
                                               "kind": "ACTIVITY", "text": activities.OPENERS[key]}]
    student.call("POST", f"{ME}/chats/{chat}/activity", {"activity_id": str(activities.IDS[key])}, 409)  # once


def test_a_waiting_opener_is_refused_when_demo_mode_is_off(student, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "help_number", "16000")
    chat = student.start()
    student.call("POST", f"{ME}/chats/{chat}/activity", {"activity_id": str(activities.IDS["memory"])}, 404)
    student.call("POST", f"{ME}/chats/{chat}/activity", {"activity_id": str(uuid.uuid4())}, 404)


def test_the_openers_and_the_word_list_are_fixed_texts():
    assert set(activities.OPENERS) == {"memory", "tiny", "plan"}
    assert chats.CARDS_EVERY == 3
