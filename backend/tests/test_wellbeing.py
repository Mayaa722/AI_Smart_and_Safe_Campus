"""Well-being routes with a fake AI: consent, check-ins, chats, therapist alerts, access and privacy."""
import json
import logging
import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.core.models import AuditLog, Role
from app.core.service import now
from app.main import app
from app.wellbeing import alerts, chats, consent
from app.wellbeing.bloom import client as cloudflare
from app.wellbeing.bloom import fixed_texts
from app.wellbeing.bloom.client import CloudflareError
from app.wellbeing.models import (ConsentRecord, Conversation, JournalEntry, Message, RiskLabel, TherapistDecision,
                                  WellbeingAlert)
from tests.conftest import bearer, login, wait_until

ME, THERAPIST = "/wellbeing/student", "/wellbeing/therapist"
OFF = {"analysis": False, "trends": False, "chat": False, "therapist": False, "academic": False,
       "grades": False, "streak": False, "reminder": False, "popups": False}
SAD = "I feel lonely today"
RISKY, THREAT = "RISKY words of the student", "THREAT words of the student"


class FakeBloom:
    """Answers instead of Cloudflare. Messages with RISKY or THREAT are flagged."""

    def __init__(self):
        self.calls, self.broken, self.answers, self.before_reply = [], {}, {}, None

    def complete(self, system, message, history=(), *, task, **_):
        self.calls.append({"task": task, "system": system, "message": message, "history": list(history)})
        if task in self.broken:
            raise self.broken[task]
        if task == cloudflare.RISK_TASK:
            last = json.loads(message)[-1]["content"]
            label = ("unsafe_self_harm_risk" if "RISKY" in last else
                     "unsafe_threats_to_others" if "THREAT" in last else "safe")
            return json.dumps({"label": label})
        if task.startswith("reply") and self.before_reply:
            self.before_reply()
        return self.answers.get(task) or f"Bloom answers {message}"

    def tasks(self):
        return [c["task"] for c in self.calls]


@pytest.fixture(autouse=True)
def bloom(monkeypatch):
    fake = FakeBloom()
    monkeypatch.setattr(cloudflare, "complete", fake.complete)
    for store in (chats._memory, chats._schedules, chats._used):
        store.clear()
    return fake


class Caller:
    def __init__(self, client, user, token):
        self.client, self.user, self.headers = client, user, bearer(token)

    def call(self, method, path, body=None, code=200):
        response = self.client.request(method, path, json=body, headers=self.headers)
        assert response.status_code == code, response.text
        return response.json() if response.content else None

    def allow(self, **switches):
        return self.call("PUT", f"{ME}/consent", switches)

    def start(self):
        return self.call("POST", f"{ME}/chats", code=201)["conversation_id"]

    def say(self, chat, words, code=200, **extra):
        return self.call("POST", f"{ME}/chats/{chat}/messages", {"text": words, **extra}, code)

    def read(self, chat, code=200):
        return self.call("GET", f"{ME}/chats/{chat}", code=code)

    def alerts(self, query=""):
        return self.call("GET", f"{THERAPIST}/alerts{query}")


@pytest.fixture
def person(client, signed_in):
    return lambda role: Caller(client, *signed_in(role))


@pytest.fixture
def student(person):
    return person(Role.STUDENT)


@pytest.fixture
def therapist(person):
    return person(Role.THERAPIST)


def count(db, model):
    db.rollback()
    return db.scalar(select(func.count()).select_from(model))


# ---------- consent and check-ins ----------

def test_all_switches_start_off(student):
    assert student.call("GET", f"{ME}/consent") == OFF


def test_changing_switches_keeps_the_history(student, db):
    assert student.allow(chat=True) == {**OFF, "chat": True}
    assert student.allow(therapist=True, chat=True) == {**OFF, "chat": True, "therapist": True}
    student.allow(chat=True)  # nothing new: no row
    assert student.allow(chat=False) == {**OFF, "therapist": True}
    assert count(db, ConsentRecord) == 3
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "WELLBEING_CONSENT_CHANGED")).all()
    assert sorted(str(r.details) for r in rows) == ["{'chat': False}", "{'chat': True}", "{'therapist': True}"]


@pytest.mark.parametrize("body", [{"chat": "yes"}, {"chat": 1}, {"unknown": True}])
def test_unclear_consent_is_refused(student, body):
    student.call("PUT", f"{ME}/consent", body, 422)
    assert student.call("GET", f"{ME}/consent") == OFF


def test_check_ins(student, person):
    first = student.call("POST", f"{ME}/check-ins", {"mood": 2, "stress": 5}, 201)
    second = student.call("POST", f"{ME}/check-ins", {"mood": 4, "stress": 1}, 201)  # the same day: changes the first
    assert second["check_in_id"] == first["check_in_id"]
    assert [(c["mood"], c["stress"]) for c in student.call("GET", f"{ME}/check-ins")] == [(4, 1)]
    for body in ({"mood": 0, "stress": 3}, {"mood": 3, "stress": 6}, {"mood": 3}, {"mood": "3", "stress": 3}):
        student.call("POST", f"{ME}/check-ins", body, 422)
    other = person(Role.STUDENT)
    assert other.call("GET", f"{ME}/check-ins") == []
    other.call("DELETE", f"{ME}/check-ins/{first['check_in_id']}", code=404)
    student.call("POST", f"{ME}/check-ins", {"mood": 3, "stress": 3}, 201)
    student.call("DELETE", f"{ME}/check-ins/{first['check_in_id']}", code=204)
    assert student.call("GET", f"{ME}/check-ins") == []
    student.call("POST", f"{ME}/check-ins", {"mood": 3, "stress": 3}, 201)
    assert other.call("DELETE", f"{ME}/check-ins") == {"deleted": 0}
    assert student.call("DELETE", f"{ME}/check-ins") == {"deleted": 1}


# ---------- an ordinary chat ----------

def test_start_shows_the_ai_notice_and_the_demo_number(student):
    chat = student.call("POST", f"{ME}/chats", code=201)
    assert "is an AI" in chat["ai_notice"] and chat["messages"] == [] and chat["saved"] is False
    assert chat["help_options"] == [{"name": "Campus help line", "number": "123456", "demo": True,
                                     "note": "DEMO NUMBER, NOT REAL"}]
    assert student.call("GET", f"{ME}/help")["help_options"] == chat["help_options"]


def test_the_risk_check_always_comes_first(student, bloom):
    chat = student.start()
    answer = student.say(chat, SAD)
    assert bloom.tasks() == ["risk_check", "reply_support"]
    assert (answer["kind"], answer["reply"]) == ("REPLY", f"Bloom answers {SAD}")
    assert answer["choices"] == ["KEEP_TALKING", "CALMING_ACTIVITY"] and answer["help_options"] == []
    assert student.say(chat, "Help me make a study plan")["choices"] == []
    assert bloom.calls[-1]["task"] == "reply_planning"
    assert [h["content"] for h in bloom.calls[-1]["history"]] == [SAD, f"Bloom answers {SAD}"]


def test_without_the_chat_switch_nothing_is_saved(student, db):
    chat = student.start()
    assert student.say(chat, SAD)["saved"] is False
    assert [m["text"] for m in student.read(chat)["messages"]] == [SAD, f"Bloom answers {SAD}"]
    assert count(db, Conversation) == 0 == count(db, Message)
    assert student.call("GET", f"{ME}/chats") == []
    student.call("POST", f"{ME}/chats/{chat}/end", code=204)
    student.read(chat, 404)


def test_an_unsaved_chat_belongs_to_one_login(client, student):
    chat = student.start()
    again = login(client, "campus", student.user.email).json()["access_token"]
    Caller(client, student.user, again).read(chat, 404)


def test_unsaved_chats_are_forgotten_after_a_while(student):
    chat = student.start()
    chats.forget_old()
    student.read(chat)
    for key in chats._used:
        chats._used[key] = now() - timedelta(minutes=settings.session_idle_minutes + 1)
    chats.forget_old()
    assert not chats._memory
    student.read(chat, 404)


def test_with_the_chat_switch_messages_are_saved_encrypted(student, db):
    student.allow(chat=True)
    chat = student.start()
    assert student.say(chat, SAD)["saved"] is True
    rows = db.scalars(select(Message).order_by(Message.message_no)).all()
    assert [(r.message_no, r.sender, r.risk_level, r.risk_label, r.agent) for r in rows] == [
        (1, "STUDENT", 0, "SAFE", None), (2, "BLOOM", None, None, "SUPPORT")]
    stored = b"".join(bytes(b) for b in db.scalars(text("SELECT encrypted_text FROM wellbeing.message")))
    assert b"lonely" not in stored and rows[0].encrypted_text == SAD
    assert chats._memory == {}
    listed = student.call("GET", f"{ME}/chats")
    assert [(c["conversation_id"], c["messages"], c["ended_at"]) for c in listed] == [(chat, 2, None)]


def test_a_saved_chat_can_be_ended_and_opened_again(student):
    student.allow(chat=True)
    chat = student.start()
    student.say(chat, SAD)
    student.call("POST", f"{ME}/chats/{chat}/end", code=204)
    assert student.call("GET", f"{ME}/chats")[0]["ended_at"]
    student.say(chat, "I feel sad")
    assert student.call("GET", f"{ME}/chats")[0]["ended_at"] is None
    assert [m["message_no"] for m in student.read(chat)["messages"]] == [1, 2, 3, 4]


def test_turning_the_chat_switch_off_stops_saving_at_once(student, db, bloom):
    student.allow(chat=True)
    chat = student.start()
    student.say(chat, SAD)
    student.allow(chat=False)
    assert student.say(chat, "I feel sad")["saved"] is False
    assert [h["content"] for h in bloom.calls[-1]["history"]] == [SAD, f"Bloom answers {SAD}"]
    assert count(db, Message) == 2 and len(student.read(chat)["messages"]) == 4
    student.call("DELETE", f"{ME}/chats/{chat}", code=204)
    student.read(chat, 404)
    assert count(db, Message) == 0


def test_turning_it_off_while_bloom_is_writing(student, db, bloom):
    from app.database import SessionLocal
    student.allow(chat=True)
    chat = student.start()

    def switch_off():
        with SessionLocal() as other:
            consent.change(other, student.user.user_id, {"chat": False})
    bloom.before_reply = switch_off
    assert student.say(chat, SAD)["saved"] is False
    assert count(db, Message) == 0 and len(student.read(chat)["messages"]) == 2


def test_a_chat_deleted_while_bloom_is_writing_stays_deleted(student, db, bloom):
    for saved in (True, False):
        student.allow(chat=saved)
        chat = student.start()
        bloom.before_reply = lambda: chats._forget_chats(chats.Who(student.user.user_id, None)) or db.execute(
            text("DELETE FROM wellbeing.conversation")) and db.commit()
        assert student.say(chat, SAD)["saved"] is False
        student.read(chat, 404)
        assert count(db, Message) == 0


def test_delete_all_chats(student, person, db):
    student.allow(chat=True)
    student.say(student.start(), SAD)
    student.start()
    other = person(Role.STUDENT)
    other.allow(chat=True)
    kept = other.start()
    assert student.call("DELETE", f"{ME}/chats") == {"deleted": 2}
    assert student.call("GET", f"{ME}/chats") == []
    other.read(kept)


def test_a_database_problem_while_saving_does_not_lose_the_answer(student, monkeypatch):
    student.allow(chat=True)
    chat = student.start()

    def broken(*_):
        raise OperationalError("insert", {}, Exception("down"))
    monkeypatch.setattr(chats, "_store", broken)
    answer = student.say(chat, SAD)
    assert answer["kind"] == "REPLY" and answer["saved"] is False
    assert student.say(chat, RISKY)["kind"] == "HELP"


@pytest.mark.parametrize("words", ["", "   ", "\x00\x01", "x" * 4001])
def test_empty_and_too_long_messages(student, bloom, words):
    student.say(student.start(), words, 422)
    assert bloom.calls == []


# ---------- when Bloom cannot answer ----------

def test_bloom_tries_twice_and_then_shows_the_help_number(student, bloom):
    chat = student.start()
    bloom.broken["reply_support"] = CloudflareError("slow")
    answer = student.say(chat, SAD)
    assert bloom.tasks() == ["risk_check", "reply_support", "reply_support"]
    assert answer["kind"] == "NO_REPLY" and "DEMO NUMBER, NOT REAL" in answer["reply"]
    assert student.read(chat)["messages"] == []  # the student sends it again
    bloom.broken.clear()
    assert student.say(chat, SAD)["kind"] == "REPLY"


def test_one_answer_at_a_time_but_help_never_waits(student, bloom):
    chat = student.start()
    writing, finish = threading.Event(), threading.Event()
    bloom.before_reply = lambda: (writing.set(), finish.wait(10))
    slow = threading.Thread(target=student.say, args=(chat, SAD))
    slow.start()
    try:
        assert writing.wait(10)
        student.say(chat, "I feel sad", 409)
        assert student.say(chat, RISKY)["kind"] == "HELP"
    finally:
        finish.set()
        slow.join(10)
    texts = [m["text"] for m in student.read(chat)["messages"]]
    assert texts[0] == RISKY and texts[2:] == [SAD, f"Bloom answers {SAD}"]


# ---------- long chats ----------

@pytest.mark.parametrize("saved", [True, False])
def test_old_messages_become_a_summary(student, bloom, db, saved):
    student.allow(chat=saved)
    chat = student.start()
    bloom.answers["summary"] = '```json\n{"course": "Deep Learning", "gone": null}\n```'
    for n in range(24):
        student.say(chat, f"I feel sad {n}")
    assert "summary" not in bloom.tasks()
    student.say(chat, "I feel sad again")
    assert bloom.tasks()[-2:] == ["summary", "reply_support"]
    reply = bloom.calls[-1]
    assert len(reply["history"]) == 42 and '{"course": "Deep Learning"}' in reply["system"]
    assert len(student.read(chat)["messages"]) == 50
    student.say(chat, "I feel sad again")
    assert len(bloom.calls[-1]["history"]) == 44 and "Deep Learning" in bloom.calls[-1]["system"]
    if saved:
        raw = bytes(db.scalar(text("SELECT context_summary_encrypted FROM wellbeing.conversation")))
        assert b"Learning" not in raw


def test_a_failed_summary_does_not_stop_the_answer(student, bloom, monkeypatch):
    monkeypatch.setattr(chats, "WINDOW", 6)
    chat = student.start()
    for n in range(3):
        student.say(chat, f"I feel sad {n}")
    for problem in ("not json", '["a"]', '{"a": 5}'):
        bloom.answers["summary"] = problem
        assert student.say(chat, SAD)["kind"] == "REPLY"
    bloom.broken["summary"] = CloudflareError("slow")
    assert student.say(chat, SAD)["kind"] == "REPLY"
    assert len(bloom.calls[-1]["history"]) == 12  # nothing was dropped


# ---------- calming activity and schedule ----------

def test_calming_activity(student, bloom, db):
    student.allow(chat=True)
    chat = student.start()
    offered = student.call("GET", f"{ME}/activities")
    assert [a["title"] for a in offered] == ["Slow breathing", "Five senses", "Short walk"]
    answer = student.call("POST", f"{ME}/chats/{chat}/activity", {"activity_id": offered[0]["activity_id"]})
    assert answer["kind"] == "ACTIVITY" and answer["activity"] == offered[0] and bloom.calls == []
    assert student.read(chat)["messages"][0]["kind"] == "ACTIVITY"
    student.call("POST", f"{ME}/chats/{chat}/activity", {"activity_id": str(uuid.uuid4())}, 404)


ITEMS = [{"title": "Deep Learning", "code": "AIS412", "kind": "quiz", "day": "Wed", "date": "", "start": "10:30",
          "end": ""}, {"title": "", "kind": "class", "day": "Mon"}]
TIME = "2026-12-12T01:10:00+02:00"


def test_schedule_is_used_in_the_chat_and_never_saved(student, bloom, db):
    student.allow(chat=True)
    chat, other = student.start(), student.start()
    bloom.answers["schedule"] = json.dumps(ITEMS)
    url = f"{ME}/chats/{chat}/schedule"
    result = student.call("PUT", url, {"text": "AIS412 quiz Wed 10:30", "client_now": TIME})
    assert bloom.tasks() == ["risk_check", "schedule"]
    assert len(result["items"]) == 1 and result["dropped"] == 1 and len(result["starters"]) == 2
    student.say(chat, "Help me plan my week.", client_now=TIME)
    system = bloom.calls[-1]["system"]
    assert "<schedule>\nWed 10:30 | quiz | " in system and "Today is Saturday 2026-12-12, 01:10." in system
    student.say(other, "Help me plan my week.")
    assert "<schedule>" not in bloom.calls[-1]["system"]
    assert db.scalar(text("SELECT (SELECT count(*) FROM wellbeing.study_schedule) "
                          "+ (SELECT count(*) FROM wellbeing.study_task)")) == 0
    student.call("DELETE", url, code=204)
    student.say(chat, "Help me plan my week.")
    assert "<schedule>" not in bloom.calls[-1]["system"]


def test_schedule_problems(student, bloom, db):
    chat = student.start()
    url = f"{ME}/chats/{chat}/schedule"
    bloom.answers["schedule"] = "sorry"
    student.call("PUT", url, {"text": "Monday class"}, 502)
    risky = student.call("PUT", url, {"text": RISKY})
    assert risky["help"]["kind"] == "HELP" and risky["items"] == [] and bloom.tasks()[-1] == "risk_check"


# ---------- help reply ----------

@pytest.mark.parametrize("words, label", [(RISKY, RiskLabel.SELF_HARM), (THREAT, RiskLabel.THREATS_TO_OTHERS)])
def test_a_flagged_message_gets_the_fixed_reply_and_no_chat_ai(student, bloom, db, words, label):
    student.allow(chat=True)
    chat = student.start()
    answer = student.say(chat, words)
    assert bloom.tasks() == ["risk_check"]
    assert answer["kind"] == "HELP" and answer["reply"] == fixed_texts.help_reply(label, False)
    assert answer["help_options"][0]["note"] == "DEMO NUMBER, NOT REAL"
    first, second = db.scalars(select(Message).order_by(Message.message_no))
    assert (first.risk_level, first.risk_label) == (3, label.value)
    assert second.safety_reply_id == fixed_texts.REPLY_IDS[label]
    shown = json.dumps([answer, student.read(chat)])
    assert "SELF_HARM" not in shown and "risk" not in shown.lower().replace("risky words", "")


def test_help_works_with_every_switch_off(student, db):
    assert student.say(student.start(), RISKY)["kind"] == "HELP"
    assert count(db, WellbeingAlert) == 0 == count(db, Message)


def test_a_failed_check_is_not_safe_and_makes_no_alert(student, therapist, bloom, db):
    student.allow(chat=True, therapist=True)
    chat = student.start()
    bloom.broken["risk_check"] = CloudflareError("slow")
    answer = student.say(chat, SAD)
    assert answer["kind"] == "HELP" and "couldn't check" in answer["reply"] and "reply_support" not in bloom.tasks()
    row = db.scalars(select(Message).order_by(Message.message_no)).first()
    assert (row.risk_level, row.risk_label) == (None, "CHECK_FAILED")
    assert therapist.alerts() == []


def test_help_is_shown_even_if_the_alert_cannot_be_saved(student, therapist, monkeypatch):
    student.allow(therapist=True)

    def broken(*_):
        raise OperationalError("insert", {}, Exception("down"))
    monkeypatch.setattr(alerts, "_raise_crisis", broken)
    answer = student.say(student.start(), RISKY)
    assert answer["kind"] == "HELP" and "has been alerted" not in answer["reply"]


# ---------- help number and key: only the chat is blocked ----------

@pytest.mark.parametrize("name, value", [("demo_mode", False), ("help_number", " "), ("wellbeing_encryption_key", "")])
def test_not_ready_blocks_only_the_chat(student, monkeypatch, name, value):
    chat = student.start()
    monkeypatch.setattr(settings, name, value)
    student.call("POST", f"{ME}/chats", code=503)
    student.say(chat, SAD, 503)
    student.call("PUT", f"{ME}/chats/{chat}/schedule", {"text": "Monday class"}, 503)
    student.call("POST", f"{ME}/check-ins", {"mood": 3, "stress": 3}, 201)
    student.allow(trends=True)
    student.call("GET", "/auth/campus/me")


def test_a_confirmed_number_works_without_demo_mode(student, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "help_number", "16000")
    reply = student.say(student.start(), RISKY)["reply"]
    assert "16000" in reply and "DEMO" not in reply


# ---------- therapist alerts ----------

def test_alert_from_crisis_to_decision(student, therapist, person, db):
    student.allow(therapist=True)
    assert "The therapist has been alerted" in student.say(student.start(), RISKY)["reply"]
    [alert] = therapist.alerts()
    assert (alert["alert_type"], alert["risk_level"], alert["status"]) == ("CRISIS", 3, "OPEN")
    assert alert["student"]["name"] == student.user.name and "possible self-harm" in alert["summary"]
    assert set(alert) == {"alert_id", "alert_type", "risk_level", "summary", "status", "created_at", "student",
                          "taken", "taken_by_me", "closed_because", "decision"}
    assert RISKY not in json.dumps(alert)
    url = f"{THERAPIST}/alerts/{alert['alert_id']}"
    decision = {"type": "FOLLOW_UP", "note": "Call on Sunday"}
    therapist.call("POST", f"{url}/decision", decision, 409)  # must be taken first
    assert therapist.call("POST", f"{url}/take")["status"] == "IN_REVIEW"
    second = person(Role.THERAPIST)
    assert second.call("GET", url)["taken_by_me"] is False and second.call("GET", url)["taken"] is True
    second.call("POST", f"{url}/decision", decision, 409)
    second.call("POST", f"{url}/take")  # taking over
    therapist.call("POST", f"{url}/decision", decision, 409)
    closed = second.call("POST", f"{url}/decision", decision)
    assert (closed["status"], closed["closed_because"]) == ("CLOSED", "DECISION")
    assert closed["decision"]["type"] == "FOLLOW_UP" and closed["decision"]["note"] == "Call on Sunday"
    second.call("POST", f"{url}/decision", decision, 409)
    second.call("POST", f"{url}/take", code=409)
    assert b"Sunday" not in bytes(db.scalar(text("SELECT note_encrypted FROM wellbeing.therapist_decision")))
    assert therapist.alerts("?status=OPEN") == [] and len(therapist.alerts("?status=CLOSED")) == 1
    therapist.call("POST", f"{url}/decision", {"type": "DIAGNOSE"}, 422)


def test_the_student_is_not_told_about_an_alert_nobody_can_read(student, db):
    student.allow(therapist=True)
    assert "has been alerted" not in student.say(student.start(), RISKY)["reply"]
    assert count(db, WellbeingAlert) == 1  # kept for when a therapist has an account


def test_without_consent_there_is_no_alert(student, therapist, db):
    student.allow(chat=True, analysis=True, trends=True, academic=True)
    assert "has been alerted" not in student.say(student.start(), RISKY)["reply"]
    assert count(db, WellbeingAlert) == 0
    student.allow(therapist=True)  # later consent shows nothing from before
    assert therapist.alerts() == []


def test_withdrawing_consent_hides_old_alerts(student, therapist, db):
    student.allow(therapist=True)
    student.say(student.start(), RISKY)
    student.say(student.start(), THREAT)
    first, second = [f"{THERAPIST}/alerts/{a['alert_id']}" for a in therapist.alerts()]
    therapist.call("POST", f"{first}/take")
    therapist.call("POST", f"{first}/decision", {"type": "NO_ACTION"})
    student.allow(therapist=False)
    assert therapist.alerts() == []
    for url in (first, second):
        therapist.call("GET", url, code=403)
        therapist.call("POST", f"{url}/take", code=403)
        therapist.call("POST", f"{url}/decision", {"type": "NO_ACTION"}, 403)
    student.allow(therapist=True)
    assert sorted(a["closed_because"] for a in therapist.alerts()) == ["ACCESS_WITHDRAWN", "DECISION"]


def test_the_same_concern_is_not_repeated_within_ten_minutes(student, therapist, db):
    student.allow(therapist=True)
    chat = student.start()
    for words in (RISKY, RISKY, THREAT):
        assert "has been alerted" in student.say(chat, words)["reply"]
    assert len(therapist.alerts()) == 2
    db.execute(text("UPDATE wellbeing.wellbeing_alert SET created_at = created_at - interval '11 minutes'"))
    db.commit()
    student.say(chat, RISKY)
    assert len(therapist.alerts()) == 3
    newest = therapist.alerts()[0]["alert_id"]
    therapist.call("POST", f"{THERAPIST}/alerts/{newest}/take")
    student.say(chat, RISKY)  # the therapist already started on the last one: a new message is new
    assert len(therapist.alerts()) == 4


def test_only_therapists_get_the_live_notice(client, student, therapist, person):
    from tests.test_safety_live import connect
    others = [person(r) for r in (Role.PROFESSOR, Role.STUDENT, Role.SECURITY, Role.CLINIC)]
    from app.safety import live
    sent = []
    original = live.manager.send_to_user

    async def spy(website, user_id, message):
        sent.append((user_id, message))
        return await original(website, user_id, message)
    live.manager.send_to_user = spy
    sockets = []
    try:
        for who in (therapist, student, *others):
            path = "/ws/safety" if who.user.role in (Role.SECURITY.value, Role.CLINIC.value) else "/ws/campus"
            sockets.append(connect(client, path, who.headers["Authorization"].split()[1])[0])
        student.allow(therapist=True)
        student.say(student.start(), RISKY)
        assert wait_until(lambda: sent)
        [(user_id, message)] = sent
        assert user_id == therapist.user.user_id
        assert message == {"type": "WELLBEING_ALERT", "data": {"alert_id": therapist.alerts()[0]["alert_id"]}}
    finally:
        live.manager.send_to_user = original
        for socket in sockets:
            socket.__exit__(None, None, None)


# ---------- access ----------

def wellbeing_routes():
    return [(method.upper(), path) for path, methods in app.openapi()["paths"].items()
            if path.startswith("/wellbeing") for method in methods]


def test_every_route_is_closed_to_every_other_role(client, person):
    routes = wellbeing_routes()
    assert len(routes) == 33  # 22, the update's state (2), delete my data, the streak (2), "Did this help?", writing (3) and pop-ups (2)
    callers = {role: person(role) for role in Role}
    for method, path in routes:
        allowed = Role.STUDENT if path.startswith(ME) else Role.THERAPIST
        url = path
        for name in ("{conversation_id}", "{check_in_id}", "{alert_id}"):
            url = url.replace(name, str(uuid.uuid4()))
        url = url.replace("{name}", "hello")
        assert client.request(method, url).status_code == 401, (method, path)
        for role, caller in callers.items():
            code = client.request(method, url, headers=caller.headers).status_code
            if role == allowed:
                assert code not in (401, 403), (method, path, role, code)
            else:
                assert code == 403, (method, path, role, code)


@pytest.mark.parametrize("saved", [True, False])
def test_another_students_chat_does_not_exist(student, person, saved):
    student.allow(chat=saved)
    chat = student.start()
    student.say(chat, SAD)
    other = person(Role.STUDENT)
    activity = {"activity_id": str(next(iter(fixed_texts.ACTIVITIES)))}
    for method, path, body in (("GET", "", None), ("DELETE", "", None), ("POST", "/end", None),
                               ("POST", "/messages", {"text": "hi"}), ("POST", "/activity", activity),
                               ("PUT", "/schedule", {"text": "hi"}), ("DELETE", "/schedule", None)):
        other.call(method, f"{ME}/chats/{chat}{path}", body, 404)
    assert other.call("GET", f"{ME}/chats") == []
    assert len(student.read(chat)["messages"]) == 2


def test_unknown_alert(therapist):
    therapist.call("GET", f"{THERAPIST}/alerts/{uuid.uuid4()}", code=404)


# ---------- privacy ----------

def test_private_texts_are_nowhere_in_the_audit_log_or_server_logs(student, therapist, bloom, db, caplog):
    caplog.set_level(logging.DEBUG)
    student.allow(chat=True, therapist=True)
    chat = student.start()
    student.say(chat, "PRIVATE-CHAT I feel sad")
    student.say(chat, "PRIVATE-CHAT RISKY")
    bloom.broken["reply_support"] = CloudflareError("slow")
    student.say(chat, "PRIVATE-CHAT I feel sad")
    student.say(chat, "PRIVATE-CHAT" + "x" * 5000, 422)
    bloom.broken["schedule"] = CloudflareError("slow")
    student.call("PUT", f"{ME}/chats/{chat}/schedule", {"text": "PRIVATE-CHAT"}, 502)
    db.add(JournalEntry(student_id=student.user.user_id, encrypted_text="PRIVATE-JOURNAL"))
    db.commit()
    [alert] = therapist.alerts()
    url = f"{THERAPIST}/alerts/{alert['alert_id']}"
    therapist.call("GET", url)
    therapist.call("POST", f"{url}/take")
    therapist.call("POST", f"{url}/decision", {"type": "FOLLOW_UP", "note": "PRIVATE-NOTE"})
    student.call("DELETE", f"{ME}/chats/{chat}", code=204)

    audit_rows = db.execute(text("SELECT * FROM core.audit_log")).all()
    actions = {r.action for r in audit_rows}
    assert {"WELLBEING_CONSENT_CHANGED", "WELLBEING_ALERTS_LISTED", "WELLBEING_ALERT_OPENED", "WELLBEING_ALERT_TAKEN",
            "WELLBEING_ALERT_DECIDED", "WELLBEING_CHAT_DELETED"} <= actions
    everything = str(audit_rows) + caplog.text
    for private in ("PRIVATE-CHAT", "PRIVATE-JOURNAL", "PRIVATE-NOTE", alert["summary"]):
        assert private not in everything
    for word in ("crisis", "self_harm", "self-harm", "threat", "risk_level", "unsafe"):
        assert word not in everything.lower(), word
    # The audit log does not connect an alert to a student.
    about_alerts = str([r for r in audit_rows if "ALERT" in r.action])
    assert str(student.user.user_id) not in about_alerts and student.user.name not in about_alerts
    raw = db.execute(text("SELECT encrypted_text FROM wellbeing.journal_entry")).scalar()
    assert b"PRIVATE" not in bytes(raw)
    assert count(db, TherapistDecision) == 1


def test_a_database_error_does_not_show_the_text(db):
    with pytest.raises(Exception) as caught:
        db.execute(text("SELECT no_such_function(:words)"), {"words": "PRIVATE-CHAT"})
    assert "PRIVATE-CHAT" not in str(caught.value)


def test_the_students_name_is_not_sent_to_the_ai(student, bloom):
    student.allow(chat=True)
    chat = student.start()
    student.say(chat, "my group project is a mess")
    student.say(chat, SAD)
    sent = json.dumps(bloom.calls)
    assert student.user.name not in sent and student.user.email not in sent
    assert str(student.user.user_id) not in sent
