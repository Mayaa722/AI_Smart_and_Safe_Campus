"""Authenticated API -> job -> actual model adapters -> mocked HTTP."""
import json
import sqlite3

import pytest
import requests
from sqlalchemy import select

from app.config import settings
from app.education import ai
from app.education.models import GeneratedEducationalContent
from smartcampus import calls
from smartcampus.config import RUNS_DIR
from tests.education_fakes import FakeAI, SECRET_EXPLANATION, slide_ids
from tests.test_education import (campus, search, STUD, PROF, upload, make_content, publish, ask)


@pytest.fixture
def fake_ai(monkeypatch, tmp_path):
    # The campus fixture expects this name. No Lecture client is replaced.
    fake = FakeAI()
    config = tmp_path / "limits.json"
    config.write_text(json.dumps({"limits": {name: {"rpm": 500, "tpm": 500000}
        for name in ("groq-gpt-oss-120b", "gemini-3.5-flash-lite")}}))
    monkeypatch.setattr(settings, "education_ai_enabled", True)
    monkeypatch.setattr(settings, "education_ai_config", config)
    monkeypatch.setattr(calls, "LOG", tmp_path / "calls.jsonl")
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(key, "fixture-credential")
    fake.reject = None

    def post(url, **kw):
        assert kw["allow_redirects"] is False
        body = kw["json"]
        gemini = "generateContent" in url
        if gemini:
            schema = body["generationConfig"]["responseJsonSchema"]
            user = body["contents"][0]["parts"][0]["text"]
        else:
            schema = body["response_format"]["json_schema"]["schema"]
            user = body["messages"][1]["content"]
            if isinstance(user, list):
                user = user[0]["text"]
        kind = fake.kind(schema)
        fake.calls.append((kind, user))
        response = requests.Response()
        response.headers["content-type"] = "application/json"
        response.headers["x-request-id"] = "fixture-receipt"
        if fake.reject == kind:
            response.status_code = 401
            response._content = b'{"error":{"message":"fixture-credential"}}'
            return response
        if "best_option" in schema["properties"]:
            item = json.loads(user.split("<quiz_item>")[1].split("</quiz_item>")[0])
            assert "key" not in item and SECRET_EXPLANATION not in user
            best = next(k for k, v in item["options"].items() if "TCP" in v)
            answer = json.dumps({
                "option_judgments": {k: {"judgment": "correct" if k == best else "incorrect", "reason": ""}
                                     for k in "ABCD"},
                "defensible_options": [best], "best_option": best, "verdict": "single_answer",
                "supporting_ids": slide_ids(user)[:1], "quote": user.split("<text>")[1].split("</text>")[0],
                "stem_issues": []})
        elif "distractor_quality" in schema["properties"]:
            answer = json.dumps({
                "answerable_from_cited": True, "explanation_correct": {"value": True, "reason": ""},
                "distractor_quality": [{"option": k, "label": "plausible", "reason": ""} for k in "BCD"],
                "cues": [], "stem_quality": {"label": "clear", "reason": ""}, "bloom_level_actual": "understand",
                "bloom_matches": True, "trivial": False, "verdict": "pass", "fixes": []})
        else:
            answer = json.dumps(fake.respond("", user, schema, []))
        data = ({"candidates": [{"content": {"parts": [{"text": answer}]}, "finishReason": "STOP"}],
                 "usageMetadata": {"promptTokenCount": 21, "candidatesTokenCount": 10}} if gemini else
                {"choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 31, "completion_tokens": 11}})
        response.status_code = 200
        response._content = json.dumps(data).encode()
        return response
    monkeypatch.setattr(requests, "post", post)
    return fake


def test_real_dispatch_workflows(campus, fake_ai, db):
    c, lid = campus.professor, campus.lecture_id
    c.done(upload(c, lid))
    fake_ai.reject = "check"
    assert "authentication" in c.failed(make_content(c, lid))
    assert not db.scalar(select(GeneratedEducationalContent))
    fake_ai.reject = None
    content = c.done(make_content(c, lid))["content_id"]
    assert fake_ai.count("summary") == 1
    publish(c, content)
    other = c.done(make_content(c, lid, "EXPLANATION", "TCP ordered delivery"))["content_id"]
    assert c.get(f"{PROF}/content/{other}")["status"] == "VALIDATED"
    sid, result = ask(campus, "What does TCP guarantee?")
    assert result["message"]["slides"]
    ask(campus, "What about that?", session_id=sid)
    made = campus.student.done(campus.student.post(f"{STUD}/lectures/{lid}/quizzes", {"questions": 3}))
    body = campus.student.get(f"{STUD}/quizzes/{made['quiz_id']}")
    assert len(body["questions"]) == 3 and SECRET_EXPLANATION not in json.dumps(body)
    assert {"summary", "explain", "concepts", "check", "quiz", "query"} <= {c for c, _ in fake_ai.calls}
    path = RUNS_DIR / "dispatch" / "requests.sqlite3"
    with sqlite3.connect(path) as ledger:
        assert ledger.execute("SELECT count(*) FROM events WHERE receipt='fixture-receipt'").fetchone()[0] >= len(fake_ai.calls)
        assert ledger.execute("SELECT count(*) FROM requests WHERE hits>0").fetchone()[0]
        assert ledger.execute("SELECT count(*) FROM requests WHERE state='delivered' AND response IS NULL").fetchone()[0]
    for private in (b"fixture-credential", SECRET_EXPLANATION.encode(), b"What does TCP guarantee?"):
        assert private not in path.read_bytes()


def test_opt_in_required(campus, fake_ai, monkeypatch):
    monkeypatch.setattr(settings, "education_ai_enabled", False)
    assert "disabled" in campus.professor.failed(upload(campus.professor, campus.lecture_id))
    assert not fake_ai.calls



def test_independent_quiz_dispatch(campus, fake_ai, monkeypatch):
    monkeypatch.setattr(settings, "practice_ai_checks", True)
    c, lid = campus.professor, campus.lecture_id
    c.done(upload(c, lid))
    publish(c, c.done(make_content(c, lid))["content_id"])
    made = campus.student.done(campus.student.post(f"{STUD}/lectures/{lid}/quizzes", {"questions": 3}))
    assert made["questions"] == 3
    with sqlite3.connect(RUNS_DIR / "dispatch" / "requests.sqlite3") as ledger:
        rows = ledger.execute("SELECT provider,task FROM events WHERE task IN ('C3','C4')").fetchall()
    assert rows.count(("groq", "C3")) >= 3 and rows.count(("openrouter", "C3")) >= 3
    assert rows.count(("groq", "C4")) >= 3
