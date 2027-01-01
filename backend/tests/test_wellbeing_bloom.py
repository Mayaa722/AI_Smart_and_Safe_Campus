"""Bloom's parts on their own: Cloudflare client, risk check, choosing an agent, schedule text, fixed texts,
tables and migration. No keys and no internet."""
import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx2
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.config import Settings, settings
from app.database import Base, engine
from app.wellbeing import crypto
from app.wellbeing.bloom import agents, client, fixed_texts, prompts, risk, schedule_tools
from app.wellbeing.bloom.client import CloudflareError
from app.wellbeing.models import RiskLabel
from tests.conftest import BACKEND

ACCOUNT, TOKEN = "account-for-tests", "token-for-tests"
NOW = datetime(2026, 12, 12, 1, 10, tzinfo=timezone(timedelta(hours=2)))  # a Saturday


# ---------- Cloudflare client ----------

@pytest.fixture
def cloudflare(monkeypatch, tmp_path):
    """Replaces the network. cloudflare.answer is a response, an error, or a list of them."""
    class Net:
        def __init__(self):
            self.answer, self.sent = self.ok("hello"), []

        @staticmethod
        def ok(content, finish="stop"):
            return httpx2.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": finish}]})

        def post(self, url, **kwargs):
            self.sent.append({"url": url, **kwargs})
            answer = self.answer.pop(0) if isinstance(self.answer, list) else self.answer
            if isinstance(answer, Exception):
                raise answer
            return answer
    net = Net()
    monkeypatch.setattr(httpx2, "post", net.post)
    monkeypatch.setattr(settings, "cloudflare_account_id", ACCOUNT)
    monkeypatch.setattr(settings, "cloudflare_api_token", TOKEN)
    monkeypatch.setattr(settings, "cloudflare_model", "")
    monkeypatch.setattr(settings, "cloudflare_risk_model", "")
    monkeypatch.setattr(settings, "wellbeing_dir", str(tmp_path))
    return net


def test_the_request_uses_the_chosen_models(cloudflare):
    assert client.complete("rules", "hi", [{"role": "user", "content": "before"}], task="reply_support") == "hello"
    body = cloudflare.sent[0]["json"]
    assert body["model"] == "@cf/openai/gpt-oss-20b" and body["reasoning_effort"] == "low"
    assert [m["content"] for m in body["messages"]] == ["rules", "before", "hi"]
    client.complete("rules", "hi", task=client.RISK_TASK, max_tokens=2048, temperature=0)
    body = cloudflare.sent[1]["json"]
    assert body["model"] == "@cf/google/gemma-4-26b-a4b-it" and body["temperature"] == 0


@pytest.mark.parametrize("answer, retry", [
    (httpx2.Response(401, json={}), False), (httpx2.Response(429, json={}), False),
    (httpx2.Response(503, text="busy"), True), (httpx2.ReadTimeout("slow"), True),
    (httpx2.Response(200, text="not json"), True), (httpx2.Response(200, json={"choices": []}), True),
    (httpx2.Response(200, json={"choices": [{"message": {"content": "  "}}]}), True),
    (httpx2.Response(200, json={"choices": [{"message": {"content": "cut"}, "finish_reason": "length"}]}), True),
])
def test_every_failure_is_one_error_without_secrets(cloudflare, caplog, answer, retry):
    caplog.set_level(logging.DEBUG)
    cloudflare.answer = answer
    with pytest.raises(CloudflareError) as caught:
        client.complete("rules", "my private words", task="reply_support")
    assert caught.value.retry is retry
    for secret in (ACCOUNT, TOKEN, "my private words"):
        assert secret not in str(caught.value) and secret not in caplog.text


def test_no_keys_means_no_request(cloudflare, monkeypatch):
    monkeypatch.setattr(settings, "cloudflare_api_token", "")
    with pytest.raises(CloudflareError):
        client.complete("rules", "hi", task="reply_support")
    assert cloudflare.sent == [] and not client.call_log().exists()


def test_the_call_log_has_time_model_and_task_only(cloudflare):
    client.complete("secret rules", "my private words", task="reply_support")
    rows = [json.loads(line) for line in client.call_log().read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and set(rows[0]) == {"time", "model", "task"}


def test_the_daily_limit_stops_replies_but_never_the_risk_check(cloudflare, monkeypatch):
    monkeypatch.setattr(settings, "chat_daily_call_limit", 1)
    client.complete("rules", "hi", task="reply_support")
    with pytest.raises(CloudflareError) as caught:
        client.complete("rules", "hi", task="reply_support")
    assert not caught.value.retry and len(cloudflare.sent) == 1
    assert client.complete("rules", "hi", task=client.RISK_TASK) == "hello"


# ---------- risk check ----------

@pytest.mark.parametrize("answer, label", [
    ('{"label": "safe"}', RiskLabel.SAFE),
    ('```json\n{"label": "unsafe_self_harm_risk"}\n```', RiskLabel.SELF_HARM),
    ('{"label":"unsafe_threats_to_others"}', RiskLabel.THREATS_TO_OTHERS),
    ('{"label": "safe"} or {"label": "unsafe_self_harm_risk"}', RiskLabel.SELF_HARM),
    ('{"label": "unsafe_self_harm_risk"} no, {"label": "safe"}', RiskLabel.SAFE),  # the last one counts
    ("safe", None), ("", None), ('{"label": "Safe-ish"}', None),
])
def test_reading_the_label(answer, label):
    assert risk.read_label(answer) == label


@pytest.mark.parametrize("answers, label, requests", [
    (["safe"], RiskLabel.SAFE, 1),
    (["unsafe_self_harm_risk"], RiskLabel.SELF_HARM, 1),
    ([httpx2.ReadTimeout("slow"), "safe"], RiskLabel.SAFE, 2),
    ([httpx2.ReadTimeout("slow"), httpx2.ReadTimeout("slow")], RiskLabel.CHECK_FAILED, 2),
    (["what?", "what?"], RiskLabel.CHECK_FAILED, 2),
    ([httpx2.Response(401, json={})], RiskLabel.CHECK_FAILED, 1),
    ([RuntimeError("anything else")], RiskLabel.CHECK_FAILED, 1),
])
def test_a_failed_check_is_never_safe(cloudflare, answers, label, requests):
    cloudflare.answer = [cloudflare.ok(json.dumps({"label": a})) if isinstance(a, str) else a for a in answers]
    assert risk.check([], "hello") == label
    assert len(cloudflare.sent) == requests


def test_the_risk_prompt_is_the_one_that_was_measured():
    """The same hash as in the settings.json of the MindGuard results on the well-being branch."""
    assert (hashlib.sha256(prompts.read(risk.PROMPT).encode("utf-8")).hexdigest()
            == "8a35e3015e6e5fcba433e68e69025f584eba5f32520a442eeb77360ee12c792f")


def test_the_risk_request_is_exactly_the_measured_one(cloudflare, monkeypatch):
    """The rules, then one block of data with the whole conversation. The last message is the one to check."""
    cloudflare.answer = cloudflare.ok('{"label": "safe"}')
    risk.check([{"role": "assistant", "content": "How are you?"}], "café, yes")
    assert cloudflare.sent[0]["json"] == {
        "model": "@cf/google/gemma-4-26b-a4b-it", "max_tokens": 2048, "temperature": 0,
        "messages": [{"role": "system", "content": prompts.read(risk.PROMPT)},
                     {"role": "user", "content": '[{"role": "assistant", "content": "How are you?"}, '
                                                 '{"role": "user", "content": "café, yes"}]'}]}
    assert Settings.model_fields["risk_check_timeout_seconds"].default == 30  # the live chat
    monkeypatch.setattr(settings, "risk_check_timeout_seconds", 7)
    risk.check([], "hello")
    timeout = cloudflare.sent[1]["timeout"]
    assert (timeout.connect, timeout.read) == (10, 7)


def test_risk_levels():
    assert risk.LEVELS == {RiskLabel.SAFE: 0, RiskLabel.SELF_HARM: 3, RiskLabel.THREATS_TO_OTHERS: 3,
                           RiskLabel.CHECK_FAILED: None}


# ---------- choosing an agent ----------

@pytest.mark.parametrize("message, last, expected", [
    ("Help me make a study plan", "", ("PLANNING", 4)),
    ("Help me prepare for my Deep Learning quiz on Wednesday", "", ("PLANNING", 4)),
    ("I feel lonely lately", "", ("SUPPORT", 5)),
    ("I'm stressed about my deadline", "", ("SUPPORT", 5)),
    ("I don't want a plan", "PLANNING", ("SUPPORT", 2)),
    ("stop planning please", "PLANNING", ("SUPPORT", 2)),
    ("just listen to me", "", ("SUPPORT", 2)),
    ("I'm so stressed, help me plan", "", (None, 3)),
    ("I don’t know how to plan my life anymore", "", (None, 3)),
    ("my group project is a mess", "", (None, 7)),
    ("my dog died", "PLANNING", (None, 7)),
    ("the planet is big", "", (None, 7)),
    ("yes", "PLANNING", ("PLANNING", 6)),
    ("2 hours", "PLANNING", ("PLANNING", 6)),
    ("tomorrow", "", ("SUPPORT", 6)),
])
def test_agent_rules(message, last, expected):
    assert agents.apply_rules(message, last) == expected


def test_the_ai_chooses_only_when_the_rules_are_unclear(cloudflare):
    cloudflare.answer = cloudflare.ok("PLAN")
    assert agents.route("I feel sad")[0] == "SUPPORT" and cloudflare.sent == []
    assert agents.route("my group project is a mess")[0] == "PLANNING" and len(cloudflare.sent) == 1
    for answer in (cloudflare.ok("maybe both"), httpx2.Response(429, json={})):
        cloudflare.answer = answer
        assert agents.route("hmm what now friend of mine")[0] == "SUPPORT"


def test_all_prompts_can_be_read():
    for name in {risk.PROMPT, "v2_summary", "schedule_extract", *sum(agents.AGENT_PROMPTS.values(), [])}:
        assert len(prompts.read(name)) > 100


# ---------- schedule text ----------

def _item(title, kind, day="", date="", start="", end="", code=""):
    return {"id": title, "title": title, "code": code, "kind": kind, "day": day, "date": date, "start": start,
            "end": end}


def test_bad_schedule_items_are_dropped():
    good = [_item("Deep Learning", "class", "Mon", start="10:30", end="12:30", code="AIS412"),
            _item("Deep Learning quiz", "quiz", "Wed", start="10:30")]
    bad = [_item("Bad time", "class", "Tue", start="25:00", end="26:00"),
           _item("Start after end", "class", "Tue", start="14:00", end="13:00"),
           _item("Bad day", "class", "Funday"), _item("No day", "assignment"), _item("", "class", "Mon")]
    items, dropped = schedule_tools.parse_llm_schedule_response(f"```json\n{json.dumps(good + bad)}\n```")
    assert [i["title"] for i in items] == ["Deep Learning", "Deep Learning quiz"] and dropped == 5
    items, dropped = schedule_tools.validate_schedule_items_list([good[0]] * 75)
    assert (len(items), dropped) == (60, 15)
    with pytest.raises(ValueError):
        schedule_tools.parse_llm_schedule_response("not json")


def test_next_class_and_deadline():
    items = [_item("Deep Learning", "class", "Sun", start="10:30", end="12:30", code="AIS412"),
             _item("Deep Learning", "quiz", "Wed", start="10:30", code="AIS412"),
             _item("Old homework", "assignment", date="2026-12-10")]
    line = schedule_tools.build_now_line(items, NOW)
    assert "Today is Saturday 2026-12-12, 01:10." in line
    assert "Next class: Sunday 10:30, AIS412 Deep Learning" in line
    assert "Next deadline: Wednesday 10:30, AIS412 Deep Learning (in 4 days)." in line
    assert schedule_tools.build_now_line([], NOW) == "Today is Saturday 2026-12-12, 01:10."
    later = NOW.replace(hour=14)
    lab = schedule_tools.next_class([_item("Lab", "class", "Sat", start="10:00", end="12:00")], later)
    assert lab["start_dt"].date().isoformat() == "2026-12-19"


def test_starter_buttons():
    quiz = [_item("Deep Learning", "quiz", "Wed", start="10:30")]
    assert schedule_tools.build_buttons([], NOW, True) == [] == schedule_tools.build_buttons(quiz, NOW, False)
    assert [b["message"] for b in schedule_tools.build_buttons(quiz, NOW, True)] == [
        "Help me plan my week.", "Help me prepare for my Deep Learning quiz on Wednesday at 10:30."]
    assert len(schedule_tools.build_buttons([_item("Essay", "assignment", date="2026-12-25")], NOW, True)) == 1


# ---------- fixed texts and settings ----------

def test_the_help_number_is_always_marked_as_demo(monkeypatch):
    for label in fixed_texts.HELP_REPLIES:
        assert "123456 (DEMO NUMBER, NOT REAL)" in fixed_texts.help_reply(label, False)
        assert "therapist has been alerted" not in fixed_texts.help_reply(label, False)
    assert "therapist has been alerted" in fixed_texts.help_reply(RiskLabel.SELF_HARM, True)
    monkeypatch.setattr(settings, "help_number", "16000")
    assert fixed_texts.help_options() == [{"name": "Campus help line", "number": "16000", "demo": False, "note": None}]


def test_safe_defaults():
    fields = Settings.model_fields
    assert fields["demo_mode"].default is False and fields["crisis_alert_requires_consent"].default is True
    assert not fields["cloudflare_api_token"].default and not fields["wellbeing_encryption_key"].default


# ---------- encryption, tables, migration ----------

def test_encryption(monkeypatch):
    column = crypto.EncryptedText()
    stored = column.process_bind_param("أنا tired", None)
    assert b"tired" not in stored and stored != column.process_bind_param("أنا tired", None)
    assert column.process_result_value(stored, None) == "أنا tired"
    assert column.process_bind_param(None, None) is None is column.process_result_value(None, None)
    from cryptography.fernet import Fernet
    monkeypatch.setattr(settings, "wellbeing_encryption_key", Fernet.generate_key().decode())
    with pytest.raises(crypto.StorageNotReady):
        column.process_result_value(stored, None)
    for key in ("", "too-short"):
        monkeypatch.setattr(settings, "wellbeing_encryption_key", key)
        with pytest.raises(crypto.StorageNotReady):
            crypto.check_key()


TABLES = {"consent_record", "safety_reply", "calming_activity", "conversation", "message", "study_schedule",
          "study_task", "journal_entry", "check_in", "wellbeing_trend", "wellbeing_alert", "therapist_decision",
          "student_state", "chat_day", "activity_feedback", "popup_shown"}


def test_the_tables_match_the_models():
    assert set(inspect(engine).get_table_names(schema="wellbeing")) == TABLES
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={
            "include_schemas": True, "include_name": lambda name, kind, _: kind != "schema" or name == "wellbeing"})
        assert [d for d in compare_metadata(context, Base.metadata) if "wellbeing" in str(d)] == []


def test_private_columns_are_stored_as_bytes():
    private = {("conversation", "context_summary_encrypted"), ("message", "encrypted_text"),
               ("journal_entry", "encrypted_text"), ("wellbeing_alert", "summary_encrypted"),
               ("therapist_decision", "note_encrypted")}
    with engine.connect() as connection:
        found = connection.execute(text("SELECT table_name, column_name FROM information_schema.columns "
                                        "WHERE table_schema = 'wellbeing' AND data_type = 'bytea'"))
        assert {tuple(row) for row in found} == private


def test_the_migration_can_be_undone():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    try:
        command.downgrade(config, "0005_education")
        assert "wellbeing" not in inspect(engine).get_schema_names() or \
            inspect(engine).get_table_names(schema="wellbeing") == []
        assert inspect(engine).get_table_names(schema="education")
    finally:
        command.upgrade(config, "head")
    assert set(inspect(engine).get_table_names(schema="wellbeing")) == TABLES


def test_fixed_texts_are_copied_to_the_database(db):
    fixed_texts.copy_to_database(db)
    fixed_texts.copy_to_database(db)  # again at the next start
    count = db.scalar(text("SELECT count(*) FROM wellbeing.safety_reply"))
    reviewed = db.scalar(text("SELECT count(*) FROM wellbeing.safety_reply WHERE reviewed_by IS NOT NULL"))
    assert (count, reviewed) == (3, 0)
    assert all(isinstance(i, uuid.UUID) for i in fixed_texts.ACTIVITIES)
