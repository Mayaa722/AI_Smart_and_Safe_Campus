"""Offline transport tests. No network, account or database needed."""
import json
import time
from email.utils import formatdate

import pytest
import requests

from smartcampus import calls, llm, managed
from smartcampus.request_journal import DispatchBlocked, job_scope

G = "gemini-3.5-flash-lite"
O = "openrouter-nemotron-super"
SCHEMA = {"type": "object", "properties": {"v": {"type": "string"}},
          "required": ["v"], "additionalProperties": False}


@pytest.fixture
def transport(tmp_path, monkeypatch):
    clock = [1800000000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    monkeypatch.setattr(time, "sleep", lambda secs: clock.__setitem__(0, clock[0] + secs))
    monkeypatch.setattr(calls, "LOG", tmp_path / "calls.jsonl")
    monkeypatch.setattr(calls, "_limit", 0)
    sent, queue = [], []

    def post(url, **kw):
        assert kw["allow_redirects"] is False
        sent.append((clock[0], url, kw["json"]))
        outcome = queue.pop(0) if queue else '{"v":"sensitive-response"}'
        if isinstance(outcome, Exception):
            raise outcome
        r = requests.Response()
        r.status_code = 200
        r.headers["content-type"] = "application/json"
        r.headers["x-request-id"] = "trace-5"
        if isinstance(outcome, tuple):
            r.status_code, text, headers = outcome
            r.headers.update(headers)
            r._content = text.encode()
        else:
            payload = dict(candidates=[dict(content={"parts": [{"text": outcome}]}, finishReason="STOP")],
                           usageMetadata=dict(promptTokenCount=12, candidatesTokenCount=5, thoughtsTokenCount=2),
                           choices=[dict(message=dict(content=outcome), finish_reason="stop")],
                           content=[dict(type="text", text=outcome)], stop_reason="end_turn",
                           usage=dict(input_tokens=12, output_tokens=7), provider="Fixture")
            r._content = json.dumps(payload).encode()
        return r

    monkeypatch.setattr(llm.requests, "post", post)

    def client(name=G, **overrides):
        spec = dict(managed.profile()[1][name], **overrides)
        monkeypatch.setenv(spec["key_env"], "test-placeholder")
        return managed.ManagedClient(name, spec, "generator", ["doc"], tmp_path)

    with job_scope("a", False):
        yield client, sent, queue


def ask(c, prompt="secret-prompt", **kw):
    return c.generate("sys", prompt, SCHEMA, **kw)


@pytest.mark.parametrize("name", [G, "gpt-6-luna", "claude-haiku-5-5", "groq-gpt-oss-120b", O])
def test_adapter(transport, name, tmp_path):
    build, sent, _ = transport
    c = build(name)
    image = tmp_path / "page.png"
    image.write_bytes(b"fixture")
    assert ask(c, images=[("page", str(image))], max_output_tokens=180).ok
    _, url, body = sent[0]
    if name == G:
        assert "generateContent" in url and body["generationConfig"]["maxOutputTokens"] == 180
        assert len(body["contents"][0]["parts"]) > 1
    elif name.startswith("claude"):
        assert url.endswith("/messages") and body["output_config"]["format"]["schema"] == SCHEMA
        assert body["max_tokens"] == 180 and body["system"] == "sys"
    elif name.startswith("gpt"):
        assert body["max_completion_tokens"] == 180 and "temperature" not in body
        assert "max_tokens" not in body and body["reasoning_effort"] == "none"
    elif name == O:
        assert not body["provider"]["allow_fallbacks"]
    else:
        assert body["max_tokens"] == 180 and isinstance(body["messages"][1]["content"], str)
    with c.journal.transaction() as db:
        assert db.execute("SELECT input,output,receipt FROM events").fetchone() == (12, 7, "trace-5")


@pytest.mark.parametrize("delay", ["9", formatdate(1800000009, usegmt=True)])
def test_rate_resume(transport, delay):
    build, sent, queue = transport
    queue.extend([(429, "rate", {"Retry-After": delay}), requests.ConnectTimeout()])
    assert ask(build()).ok
    assert [x[0]-sent[0][0] for x in sent] == [0, 9, 11]
    assert len(calls.recent()) == 3


@pytest.mark.parametrize("status,body,error", [(429, "insufficient_quota", "Billing"),
                                               (402, "credits", "Billing"), (401, "secret", "authentication"),
                                               (429, "PerDay", "daily")])
def test_hard_stop(transport, status, body, error):
    build, sent, queue = transport
    queue.append((status, body, {}))
    with pytest.raises((DispatchBlocked, llm.QuotaExceeded), match=error):
        ask(build())
    if status != 401:
        with pytest.raises((DispatchBlocked, llm.QuotaExceeded)):
            ask(build(), "other")
    assert len(sent) == 1


@pytest.mark.parametrize("outcome", [requests.ReadTimeout(), requests.ConnectionError(), (503, "private", {})])
def test_uncertain_restart(transport, outcome):
    build, sent, queue = transport
    queue.append(outcome)
    for _ in range(2):
        with pytest.raises(DispatchBlocked, match="Reconcile"):
            ask(build())
    assert len(sent) == 1


def test_private_interruption(transport):
    build, sent, _ = transport
    c = build()
    with pytest.raises(InterruptedError), job_scope("student", True):
        assert ask(c).ok and ask(c).cached
        raise InterruptedError
    with job_scope("student", True), pytest.raises(DispatchBlocked):
        ask(build())
    with job_scope("another", True):
        assert ask(build()).ok
    with c.journal.transaction() as db:
        assert not db.execute("SELECT count(response) FROM requests").fetchone()[0]
    assert len(sent) == 2


def test_invalid_replay_and_owner(transport):
    build, sent, queue = transport
    queue.append("malformed")
    c = build()
    assert not ask(c).ok and ask(build()).cached
    assert ask(c, "repair", task="R1").ok
    with job_scope("other", False):
        assert ask(build()).ok
    assert len(sent) == 3
    assert calls.recent()[1]["task"] == "R1"
    assert all(x not in c.journal.path.read_bytes() for x in (b"sensitive-response", b"secret-prompt"))


@pytest.mark.parametrize("limits", [{"rpm": 1}, {"tpm": 5000}, {"rpd": 1},
                                    {"daily_usd_estimate_limit": 0.070241}])
def test_budgets(transport, limits):
    build, sent, _ = transport
    c = build(max_wait_seconds=0, **limits)
    assert ask(c).ok and ask(c).cached
    with pytest.raises((DispatchBlocked, llm.QuotaExceeded)):
        ask(c, "next")
    assert len(sent) == 1


def test_attempt_limit_and_input(transport, monkeypatch):
    build, sent, queue = transport
    assert not ask(build(max_input_tokens=1), "x"*100).ok and not sent
    monkeypatch.setattr(calls, "_limit", 1)
    queue.append((429, "busy", {}))
    with pytest.raises(llm.QuotaExceeded):
        ask(build())
    assert len(sent) == 1


def test_host_and_inflight(transport):
    build, sent, _ = transport
    with pytest.raises(DispatchBlocked):
        ask(build(O, host="Different", record_host=True))
    assert sent[0][2]["provider"]["only"] == ["Different"]
    c = build()
    with c.journal.transaction() as db:
        db.execute("UPDATE requests SET state='dispatch'")
    with pytest.raises(DispatchBlocked):
        ask(build(O, host="Different", record_host=True))
    assert len(sent) == 1


def test_bad_override(tmp_path):
    path = tmp_path / "settings.json"
    for field in ({"base_url": "http://localhost"}, {"rpm": -1}, {"model": "paid"}):
        path.write_text(json.dumps({"limits": {O: field}}))
        with pytest.raises(ValueError):
            managed.profile(path)

