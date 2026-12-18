"""Version 2 comparison (evaluation/compare.py). No API keys, network or search models are needed."""
import json
from types import SimpleNamespace

import pytest

from smartcampus import llm as llm_mod
from smartcampus.evaluation import compare
from smartcampus.ingest import load_document
from smartcampus.llm import LLMClient, LLMResponse, NotCached, QuotaExceeded
from smartcampus.verify import coverage_check

SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"], "additionalProperties": False}


class Reply:
    status_code, headers, text = 200, {"content-type": "application/json"}, ""

    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def models():
    return compare.load_models()


# ---------- requests ----------
def test_luna_request_uses_openai_reasoning_fields(tmp_path, monkeypatch):
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(json, url=url)
        return Reply({"choices": [{"message": {"content": '{"a": "x"}'}, "finish_reason": "stop"}], "usage": {}})

    monkeypatch.setenv("OPENAI_API_KEY", "k")
    monkeypatch.setattr(llm_mod.requests, "post", post)
    assert LLMClient("gpt-6-luna", models()["gpt-6-luna"], runs_dir=tmp_path).generate("s", "u", SCHEMA).ok
    assert sent["url"] == "https://api.openai.com/v1/chat/completions"
    assert sent["max_completion_tokens"] == 4096 and sent["reasoning_effort"] == "medium"
    assert "max_tokens" not in sent and "temperature" not in sent


def test_claude_request_sets_medium_effort(tmp_path, monkeypatch):
    import anthropic
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text='{"a": "x"}')],
                               usage=SimpleNamespace(model_dump=lambda: {"input_tokens": 1, "output_tokens": 1}))

    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(messages=SimpleNamespace(create=create)))
    assert LLMClient("claude-haiku-5.5", models()["claude-haiku-5.5"], runs_dir=tmp_path).generate("s", "u", SCHEMA).ok
    assert sent["output_config"]["effort"] == "medium" and sent["output_config"]["format"]["schema"] == SCHEMA
    assert sent["max_tokens"] == 4096 and "temperature" not in sent


def test_judge_is_pinned_to_one_host_and_uses_the_key_of_its_run(tmp_path, monkeypatch):
    sent = {}

    def post(url, headers, json, timeout):
        sent.update(json, auth=headers["Authorization"])
        return Reply({"provider": "Crusoe", "choices": [{"message": {"content": '{"a": "x"}'}, "finish_reason": "stop"}]})

    monkeypatch.setenv("OPENROUTER_KEY_LUNA", "luna-key")
    monkeypatch.setattr(llm_mod.requests, "post", post)
    response = compare.Comparison("luna", tmp_path, evidence={}).judge_client().generate("s", "u", SCHEMA)
    assert sent["auth"] == "Bearer luna-key" and response.usage["host"] == "Crusoe"
    assert sent["provider"]["allow_fallbacks"] is False and len(sent["provider"]["order"]) == 1
    assert not sent["model"].endswith(":free")


def test_writers_have_the_same_output_limit_and_judge_matches_version_1():
    m, config = models(), compare.load_config()
    assert {m[w["model"]]["max_output_tokens"] for w in config["writers"].values()} == {4096}
    old, new = m["openrouter-nemotron-super"], m[config["judge"]]
    assert old["model"] == new["model"] + ":free" and old["extra_body"]["reasoning"] == new["extra_body"]["reasoning"]
    for field in ("max_output_tokens", "max_output_tokens_limit", "max_input_tokens"):
        assert old[field] == new[field]


def test_used_up_credit_stops_the_run():
    response = Reply({"error": {"message": "Insufficient credits"}})
    response.status_code, response.text = 402, "Insufficient credits"
    with pytest.raises(QuotaExceeded):
        llm_mod._raise_for_status(response, "key")


# ---------- fairness rules ----------
class Scripted:
    """Stands in for LLMClient: returns the given errors (None = a good reply) one after another."""
    name, spec, cache_only = "w", {"model": "w"}, False

    def __init__(self, *errors):
        self.errors, self.calls = list(errors), 0

    def generate(self, system, user, **kwargs):
        self.calls += 1
        error = self.errors.pop(0)
        return LLMResponse(model="w", provider="p", error=error, parsed=None if error else {"a": "x"})


def test_a_writers_own_failure_is_final_also_after_a_restart(tmp_path):
    cut_off = "Incomplete output (finish reason: length)"
    assert compare.OnceOnly(Scripted(cut_off), tmp_path).generate("s", "u").error == cut_off
    second = Scripted(None)
    assert compare.OnceOnly(second, tmp_path).generate("s", "u").error == cut_off
    assert second.calls == 0


def test_an_outage_is_not_the_writers_failure(tmp_path):
    first = compare.OnceOnly(Scripted("HTTP 503: overloaded"), tmp_path)
    assert first.generate("s", "u").error and first.outages == 1
    assert compare.OnceOnly(Scripted(None), tmp_path).generate("s", "u").ok


def test_three_failed_calls_in_a_row_stop_the_run(tmp_path):
    client = compare.OnceOnly(Scripted(*["HTTP 401: bad key"] * 3), tmp_path)
    client.generate("s", "1"), client.generate("s", "2")
    with pytest.raises(QuotaExceeded):
        client.generate("s", "3")


def test_replay_never_calls_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_mod.requests, "post", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(NotCached):
        compare.Comparison("luna", tmp_path, evidence={}).writer_client(replay=True).generate("s", "u", SCHEMA)


def test_missing_evidence_stops_instead_of_searching_differently():
    with pytest.raises(SystemExit):
        compare.FrozenQuery({}).generate("s", "u")
    with pytest.raises(SystemExit):
        compare.FrozenRetriever("doc", {}).search_many(["q"])


# ---------- judge and files ----------
def test_a_cut_off_coverage_reply_is_retried_with_more_room():
    sizes = []

    class Judge:
        spec = {"max_output_tokens": 8192, "max_output_tokens_limit": 32768}

        def generate(self, *args, max_output_tokens=None, **kwargs):
            sizes.append(max_output_tokens)
            if max_output_tokens is None:
                return LLMResponse(model="j", provider="p", error="Incomplete output (finish reason: length)")
            return LLMResponse(model="j", provider="p", parsed={"points": [
                {"id": "k1", "label": "covered", "candidate_quote": "", "reason": ""}]})

    slide = {"source_id": "d:p1", "page": 1, "title": "t", "text": "x", "tables": []}
    result = coverage_check(Judge(), "L", [slide], [{"id": "k1", "point": "x", "slide_ids": ["d:p1"]}], "x", "summary")
    assert result["coverage"] == 1.0 and sizes == [None, 24576]


def test_image_paths_follow_the_lecture_folder(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "p0001.png").write_bytes(b"x")
    page = {"image": "D:\\Other_PC\\runs\\lectures\\abc\\pages\\p0001.png"}
    (tmp_path / "document.json").write_text(json.dumps({"pages": [page]}), encoding="utf-8")
    assert load_document("abc", tmp_path)["pages"][0]["image"] == str(tmp_path / "pages" / "p0001.png")


# ---------- the whole run ----------
def fake_reply(schema, user):
    """A minimal valid reply for any of the pipeline's schemas."""
    def build(s):
        if "enum" in s:
            return next((v for v in ("yes", "single_answer", "pass", "true", "covered", "supported") if v in s["enum"]), s["enum"][0])
        kind = s["type"]
        if kind == "object":
            return {k: build(v) for k, v in s["properties"].items()}
        return {"array": [], "string": "text", "integer": 0, "boolean": True}[kind]
    return build(schema)


@pytest.mark.skipif(not compare.EVIDENCE.exists() or not compare.PROCESSED.exists(), reason="shared files not present")
def test_write_solve_judge_and_resume_without_new_calls(tmp_path, monkeypatch):
    calls = []

    def generate(self, system, user, schema=None, images=None, temperature=0.0, max_output_tokens=None, task=""):
        path = self.cache_dir / (compare._key(self.name, system, user, schema) + ".json")
        if path.exists():
            return LLMResponse(model=self.spec["model"], provider="fake", parsed=json.loads(path.read_text(encoding="utf-8")))
        if self.cache_only:
            raise NotCached(self.name)
        calls.append(self.name)
        parsed = fake_reply(schema, user)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(parsed), encoding="utf-8")
        return LLMResponse(model=self.spec["model"], provider="fake", parsed=parsed)

    monkeypatch.setattr(LLMClient, "generate", generate)
    run = compare.Comparison("claude", tmp_path, log=lambda m: None)
    names = ["data_analysis"]
    assert run.judge(names) is False and not calls  # nothing written yet: the judge stage must not call the writer
    assert run.write(names) and set(calls) == {"claude-haiku-5.5"}
    assert run.solve(names)
    calls.clear()
    assert run.judge(names) and set(calls) <= {run.config["judge"]}
    calls.clear()
    assert run.write(names) and run.solve(names) and run.judge(names) and not calls
    assert compare.score(run, "A")["Summaries produced"] == "1 / 1"
