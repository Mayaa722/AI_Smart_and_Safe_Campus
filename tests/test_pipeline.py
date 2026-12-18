"""End-to-end with a fake model (no API calls) and the hash embedder (no downloads)."""
import json
import re

from conftest import slide_ids_in

from smartcampus import schemas
from smartcampus.features import quiz as quiz_feature
from smartcampus.features.explain import ExplanationSession, answer, quiz_followup_session
from smartcampus.features.summary import summarize
from smartcampus.lecture import Lecture
from smartcampus.llm import FakeLLM


def text_of(user: str, sid: str) -> str:
    block = user.split(f'<slide id="{sid}"', 1)[1]
    return re.search(r"<text>(.*?)</text>", block, re.S).group(1)


def respond(system, user, schema, images):
    ids = slide_ids_in(user)
    props = set(schema["properties"])
    if props == set(schemas.DESCRIPTION["properties"]):
        sid = re.search(r'<slide id="([^"]+)"', user).group(1)
        extracted = re.search(r"<extracted_text>(.*?)</extracted_text>", user, re.S).group(1)
        kind = "administrative" if "Questions?" in extracted else "title" if "Dr. Example" in extracted else "content"
        return {"slide_id": sid, "slide_type": kind,
                "visual_elements": [{"type": "diagram", "informative": True}],
                "description": "A diagram shows a transmitter sending one signal that reaches the receiver over "
                               "a direct path and a reflected path, which interfere at the receiver and distort it. " * 2,
                "transcription": "Transmitter → Receiver (direct and reflected paths)", "tables": [],
                "search_terms": ["multipath", "reflection", "signal distortion"], "text_conflicts": [], "unreadable": []}
    if props == set(schemas.QUERY["properties"]):
        message = re.search(r"<student_message>(.*?)</student_message>", user, re.S).group(1)
        return {"needs_lecture": True, "questions": [
            {"standalone_question": message, "search_query": "TCP UDP ports transport protocol", "is_followup": True, "resolved": True}]}
    if "answer" in props:
        sid = ids[0]
        out = {"answer": f"TCP is connection-oriented [{sid}].", "citations": [sid],
               "covered_by_lecture": "yes", "follow_up": "How does UDP differ?"}
        if "evidence_notes" in props:
            out = {"evidence_notes": [{"slide_id": sid, "quote": text_of(user, sid)[:40], "use": "definition"}], **out}
        return out
    if "body" in props:
        body = "## Overview\n" + "This lecture covers networks. " * 40 + "\n## Topics\n" + " ".join(f"- point [{s}]" for s in ids) + "\n## Key takeaways\n- done"
        out = {"title": "Summary", "body": body, "citations": ids, "uncertainties": []}
        if "outline" in props:
            out = {"outline": [{"heading": "All", "slide_ids": ids, "key_points": ["x"]}], "skipped_slides": [], **out}
        return out
    if "questions" in props:
        n = int(re.search(r"Write (\d+) multiple-choice", user).group(1))
        page = ids[0].split(":p")[1]
        qs = [{"stem": f"Question {i} about the topic on page {page}?",
               "options": [f"right answer {i}", f"wrong one {i}", f"wrong two {i}", f"wrong three {i}"],
               "answer_index": 0, "bloom_level": "apply", "difficulty": "medium",
               "explanation": f"Because the slide says so [{ids[0]}].",
               "distractor_rationales": ["no", "no", "no"], "citations": [ids[0]]} for i in range(n)]
        out = {"questions": qs, "notes": ""}
        if "blueprint" in props:
            out = {"blueprint": [{"concept": "c", "slide_ids": [ids[0]], "bloom_level": "apply",
                                  "key_fact_quote": text_of(user, ids[0])[:30], "misconceptions": ["a", "b", "c"]} for _ in qs], **out}
        return out
    if props == set(schemas.C1["properties"]):
        sid = ids[0]
        return {"claims": [{"claim": "TCP is connection-oriented", "cited_ids": [sid], "label": "supported",
                            "supporting_ids": [sid], "evidence_type": "text", "quote": text_of(user, sid)[:30], "reason": ""}]}
    if props == set(schemas.C3["properties"]):
        item = json.loads(re.search(r"<quiz_item>\s*(\{.*?\})\s*</quiz_item>", user, re.S).group(1))
        best = next(k for k, v in item["options"].items() if v.startswith("right"))
        return {"option_judgments": {k: {"judgment": "correct" if k == best else "incorrect", "reason": ""} for k in "ABCD"},
                "defensible_options": [best], "best_option": best, "verdict": "single_answer",
                "supporting_ids": [ids[0]], "quote": text_of(user, ids[0])[:30], "stem_issues": []}
    if props == set(schemas.C4["properties"]):
        return {"answerable_from_cited": True, "explanation_correct": {"value": True, "reason": ""},
                "distractor_quality": [{"option": k, "label": "plausible", "reason": ""} for k in "BCD"],
                "cues": [], "stem_quality": {"label": "clear", "reason": ""}, "bloom_level_actual": "apply",
                "bloom_matches": True, "trivial": False, "verdict": "pass", "fixes": []}
    raise AssertionError(f"unexpected schema {props}")


def make_lecture(pdf_path, settings):
    fake = FakeLLM(respond)
    llms = {role: fake for role in ("generator", "describer", "query", "checker", "solver_2", "judge")}
    llms["solver_2"] = FakeLLM(respond, name="independent")
    llms["solver_2"].calls = fake.calls
    return Lecture.from_file(pdf_path, settings, "networks.pdf", llms=llms), fake


def test_ingest_structure_and_descriptions(pdf_path, settings):
    lecture, fake = make_lecture(pdf_path, settings)
    pages = lecture.document["pages"]
    assert len(pages) == 7 and all(p["image"] for p in pages)
    assert pages[0]["slide_type"] in ("title", "content")
    assert pages[-1]["slide_type"] in ("administrative", "section_divider")
    assert any(p["tables"] for p in pages), "table on the storage slide should be detected"
    from smartcampus.describe import needs_description
    needed = [p for p in pages if needs_description(p)]
    assert needed and all(p.get("description") for p in needed)
    assert not needs_description(pages[2]), "a long text-only slide is not sent for description"
    assert all(call["images"] for call in fake.calls if call["task"] == "describe")


def test_retrieval_finds_relevant_slide(pdf_path, settings):
    lecture, _ = make_lecture(pdf_path, settings)
    result = lecture.retriever.search("connection-oriented transport protocol ports")
    assert result["selected"][0]["page"] == 3
    assert all(s["page"] != 7 for s in result["selected"])  # administrative slide filtered
    multi = lecture.retriever.search_many(["TCP ports", "multipath signal distortion"])
    pages = {s["page"] for s in multi["selected"]}
    assert {3, 5} <= pages


def test_explanation_versions_and_followup(pdf_path, settings):
    lecture, fake = make_lecture(pdf_path, settings)
    for version in ("A", "B"):
        session = ExplanationSession()
        turn = answer(lecture, session, "What is TCP?", "direct", version, verify=True)
        assert turn["status"] == "verified", turn
        assert turn["output"]["covered_by_lecture"] == "yes"
        follow = answer(lecture, session, "and why does it need ports?", "hint", version, verify=False)
        assert follow["query_prep"]["used_model"] is True
        assert len(session.history) == 4
    explain_calls = [c for c in fake.calls if c["task"].startswith("explain")]
    assert "<conversation_history>" in explain_calls[-1]["user"]


def test_summary(pdf_path, settings):
    lecture, _ = make_lecture(pdf_path, settings)
    for version in ("A", "B"):
        record = summarize(lecture, version, verify=True)
        assert record["output"] and record["status"] == "verified"
        assert all(sid in {p["source_id"] for p in lecture.document["pages"]} for sid in record["output"]["citations"])


def test_quiz_generate_verify_grade_and_followup(pdf_path, settings):
    lecture, _ = make_lecture(pdf_path, settings)
    for version in ("A", "B"):
        quiz = quiz_feature.generate(lecture, 4, version, verify=True)
        assert len(quiz["questions"]) == 4 and all(s == "verified" for s in quiz["item_status"])
        result = quiz_feature.grade(quiz, [q["answer_index"] for q in quiz["questions"]])
        assert result["score"] == 4
    session = quiz_followup_session(quiz["questions"][0], (quiz["questions"][0]["answer_index"] + 1) % 4)
    turn = answer(lecture, session, "why is my answer wrong?", "direct", "A", verify=False)
    assert turn["output"] is not None and session.quiz_slide_ids[0] in turn["evidence_slides"]


class QuotaLLM(FakeLLM):
    """A checker whose provider daily limit is used up."""
    def generate(self, *args, **kwargs):
        from smartcampus.llm import QuotaExceeded
        raise QuotaExceeded("Provider daily quota reached: TPD")


class BrokenLLM(FakeLLM):
    """A checker that answers with an error (e.g. a non-JSON reply)."""
    def generate(self, *args, **kwargs):
        from smartcampus.llm import LLMResponse
        return LLMResponse(model="broken", provider="fake", error="Provider returned a non-JSON response")


def test_checker_quota_or_error_keeps_output_unchecked(pdf_path, settings):
    lecture, _ = make_lecture(pdf_path, settings)
    for bad in (QuotaLLM(respond), BrokenLLM(respond)):
        lecture._llms["checker"] = bad
        quiz = quiz_feature.generate(lecture, 4, "A", verify=True)
        assert len(quiz["questions"]) == 4 and all(s == "unchecked" for s in quiz["item_status"])
        assert all(it.get("check_error") for it in quiz["items"]) and not any(it.get("repair") for it in quiz["items"])
        record = summarize(lecture, "A", verify=True)
        assert record["output"] and record["status"] == "unchecked" and record["check_error"]
        turn = answer(lecture, ExplanationSession(), "What is TCP?", "direct", "A", verify=True)
        assert turn["output"] and turn["status"] == "unchecked" and turn["check_error"]


def test_quiz_checkers_see_only_cited_slides(pdf_path, settings):
    lecture, fake = make_lecture(pdf_path, settings)
    quiz = quiz_feature.generate(lecture, 4, "A", verify=True)
    checks = [c for c in fake.calls if c["task"] in ("C3", "C4")]
    assert checks and all(len(slide_ids_in(c["user"])) == 1 for c in checks)  # fake questions cite one slide
    cited = {sid for q in quiz["questions"] for sid in q["citations"]}
    assert {sid for c in checks for sid in slide_ids_in(c["user"])} <= cited


def _review_says(**changes):
    def respond_with(system, user, schema, images):
        props = set(schema["properties"])
        if props == {"question", "repair_notes"}:  # R3 repair
            sid = slide_ids_in(user)[0]
            return {"question": {"stem": "Repaired question?", "options": ["right fixed", "w1", "w2", "w3"],
                                 "answer_index": 0, "bloom_level": "remember", "difficulty": "medium",
                                 "explanation": f"Because [{sid}].", "distractor_rationales": ["no", "no", "no"],
                                 "citations": [sid]},
                    "repair_notes": [{"finding": "f", "action": "fixed", "reason": "r"}]}
        out = respond(system, user, schema, images)
        return {**out, **changes} if props == set(schemas.C4["properties"]) else out
    return respond_with


class ChecksThenErrors(FakeLLM):
    """Answers the first `ok_calls` requests, then errors (e.g. a non-JSON reply)."""
    def __init__(self, respond, ok_calls):
        super().__init__(respond, name="checker")
        self.ok_calls, self.n = ok_calls, 0

    def generate(self, *args, **kwargs):
        from smartcampus.llm import LLMResponse
        self.n += 1
        if self.n > self.ok_calls:
            return LLMResponse(model="checker", provider="fake", error="Provider returned a non-JSON response")
        return super().generate(*args, **kwargs)


def test_recheck_error_after_repair_is_unchecked_not_withheld(pdf_path, settings):
    lecture, _ = make_lecture(pdf_path, settings)
    revise = _review_says(verdict="revise", fixes=["make option B more plausible"])
    lecture._llms.update(generator=FakeLLM(revise), checker=ChecksThenErrors(revise, ok_calls=2))
    quiz = quiz_feature.generate(lecture, 1, "A", verify=True)
    item = quiz["items"][0]
    assert item["original_question"] and item["question"]["stem"] == "Repaired question?"
    assert item["status"] == "unchecked" and "non-JSON" in item["check_error"]
    assert quiz["questions"] == [item["question"]]  # released and marked unchecked, not withheld


def test_bloom_label_corrected_without_changing_verdict(pdf_path, settings):
    for verdict, expected in (("pass", "verified"), ("revise", None)):
        lecture, _ = make_lecture(pdf_path, settings)
        review = _review_says(verdict=verdict, bloom_matches=False, bloom_level_actual="remember",
                              fixes=[] if verdict == "pass" else ["weak distractor D"])
        lecture._llms.update(generator=FakeLLM(review), checker=FakeLLM(review))
        quiz = quiz_feature.generate(lecture, 1, "A", verify=True)
        item = quiz["items"][0]
        assert item["bloom_relabels"][0] == {"from": "apply", "to": "remember", "by": "fake"}
        assert item["question"]["bloom_level"] == "remember"
        if expected:
            assert item["status"] == expected
        else:  # still revised for the real problem; the recheck also says revise -> withheld
            assert item["repair"] and item["status"] == "withheld"


def _replacement_world(replacement_passes: bool):
    """Original question (and its repair) always fail review; the R4 replacement passes or fails."""
    def respond_with(system, user, schema, images):
        props = set(schema["properties"])
        if props == {"question", "repair_notes"}:
            sid = slide_ids_in(user)[0]
            stem = "Replacement question?" if "<withheld_question>" in user else "Repaired question?"
            return {"question": {"stem": stem, "options": ["right new", "w1", "w2", "w3"], "answer_index": 0,
                                 "bloom_level": "remember", "difficulty": "medium", "explanation": f"Because [{sid}].",
                                 "distractor_rationales": ["no", "no", "no"], "citations": [sid]},
                    "repair_notes": [{"finding": "f", "action": "replaced" if stem.startswith("Repl") else "fixed",
                                      "reason": "r"}]}
        out = respond(system, user, schema, images)
        if props == set(schemas.C4["properties"]):
            ok = replacement_passes and "Replacement question?" in user
            out = {**out, "verdict": "pass" if ok else "revise", "fixes": [] if ok else ["weak distractor D"]}
        return out
    return respond_with


def test_withheld_question_gets_one_checked_replacement(pdf_path, settings):
    for passes in (True, False):
        lecture, _ = make_lecture(pdf_path, settings)
        world = _replacement_world(passes)
        generator = FakeLLM(world)
        lecture._llms.update(generator=generator, checker=FakeLLM(world))
        quiz = quiz_feature.generate(lecture, 1, "A", verify=True)
        original, new = quiz["items"]
        assert original["status"] == "withheld" and original["repair"]  # one repair, then withheld
        r4 = [c for c in generator.calls if c["task"] == "R4"]
        assert len(r4) == 1 and "weak distractor D" in r4[0]["user"] and "Repaired question?" in r4[0]["user"]
        assert new["replaces"] == original["question"]["stem"]
        if passes:  # passes its first check: no repair needed
            assert new["question"]["stem"] == "Replacement question?" and "repair" not in new
            assert new["status"] == "verified" and quiz["questions"] == [new["question"]]
        else:  # fails -> one repair -> still fails the re-check -> withheld
            assert new["original_question"]["stem"] == "Replacement question?" and new["repair"] and new["recheck"]
            assert new["status"] == "withheld" and quiz["questions"] == []
        assert len(quiz["items"]) == 2  # never more than one replacement per withheld question


def test_backup_checker_takes_over_after_quota():
    from smartcampus.llm import FallbackLLM
    primary, backup = QuotaLLM(respond, name="main"), FakeLLM(respond, name="backup")
    pair = FallbackLLM(primary, backup)
    q = {"stem": "Q?", "options": ["right a", "b", "c", "d"], "answer_index": 0}
    from smartcampus.verify import blind_solve
    slides = [dict(source_id="abcdef123456:p1", page=1, text="right a")]
    first = blind_solve(pair, "L", slides, q)
    assert first["ok"] and first["model"] == "backup" and primary.quota_exhausted
    second = blind_solve(FallbackLLM(primary, backup), "L", slides, q)  # remembered: main is not called again
    assert second["model"] == "backup" and len(backup.calls) == 2


def test_non_json_reply_is_not_retried(monkeypatch, tmp_path):
    import requests
    from smartcampus import llm as llm_mod

    class Plain:
        status_code, text, headers = 200, "OK\r\n", {"content-type": "text/plain"}
    calls = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: calls.append(1) or Plain())
    monkeypatch.setenv("TEST_KEY", "x")
    client = llm_mod.LLMClient("t", {"provider": "openai_compat", "model": "m", "key_env": "TEST_KEY",
                                     "base_url": "https://example.invalid/v1"}, cache=False, runs_dir=tmp_path)
    result = client.generate("s", "u")
    assert len(calls) == 1 and "non-JSON" in result.error


def test_overloaded_provider_waits_longer_and_is_not_counted(monkeypatch, tmp_path):
    import requests
    from smartcampus import llm as llm_mod

    class Busy:
        status_code, headers = 503, {"content-type": "application/json"}
        text = '{"error": {"code": 503, "message": "This model is currently experiencing high demand."}}'
        def json(self):
            return json.loads(self.text)

    class Ok:
        status_code, headers = 200, {"content-type": "application/json"}
        def json(self):
            return {"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}], "usage": {}}
    replies, sleeps = [Busy(), Busy(), Ok()], []
    monkeypatch.setattr(requests, "post", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(llm_mod.time, "sleep", sleeps.append)
    monkeypatch.setenv("TEST_KEY", "x")
    client = llm_mod.LLMClient("t", {"provider": "openai_compat", "model": "m", "key_env": "TEST_KEY",
                                     "base_url": "https://example.invalid/v1"}, cache=False, runs_dir=tmp_path)
    result = client.generate("s", "u")
    assert result.ok and sleeps == [30.0, 60.0]  # minutes-scale back-off, not 5 s / 10 s
    assert len(client.ledger._load()) == 1  # only the request that was served counts toward the daily limit


def test_undescribed_slides_are_reported_and_retried(pdf_path, settings):
    from smartcampus.describe import UNDESCRIBED_WARNING, describe_document

    class Busy(FakeLLM):
        def generate(self, *args, **kwargs):
            from smartcampus.llm import LLMResponse
            return LLMResponse(model="fake", provider="fake", error="HTTP 503: high demand")
    lecture, fake = make_lecture(pdf_path, settings)
    for path in lecture.folder.glob("descriptions.json"):
        path.unlink()
    for page in lecture.document["pages"]:
        page.pop("description", None)
    result = describe_document(lecture.document, Busy(respond), None)
    assert result["failed"] and result["described"] == 0
    assert lecture.document["undescribed"] == result["failed"]
    assert any(w.startswith(UNDESCRIBED_WARNING) for w in lecture.document["warnings"])
    again = describe_document(lecture.document, fake, None)  # next run: provider is back
    assert again["failed"] == [] and lecture.document["undescribed"] == []
    assert not any(w.startswith(UNDESCRIBED_WARNING) for w in lecture.document["warnings"])


def test_format_error_retried_once_and_model_temperature(monkeypatch, tmp_path):
    import requests
    from smartcampus import llm as llm_mod

    class Bad:
        status_code, headers = 400, {"content-type": "application/json"}
        text = '{"error": {"message": "Failed to generate JSON", "code": "json_validate_failed"}}'
        def json(self):
            return json.loads(self.text)
    sent = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: sent.append(k["json"]) or Bad())
    monkeypatch.setenv("TEST_KEY", "x")
    client = llm_mod.LLMClient("t", {"provider": "openai_compat", "model": "m", "key_env": "TEST_KEY",
                                     "base_url": "https://example.invalid/v1", "temperature": 0.3},
                               cache=False, runs_dir=tmp_path)
    result = client.generate("s", "u", temperature=0.0)
    assert len(sent) == 2 and "json_validate_failed" in result.error  # one retry, then give up
    assert all(p["temperature"] == 0.3 for p in sent)  # the model's own temperature wins


def test_retrieval_benchmark_runs(pdf_path, settings, tmp_path, monkeypatch):
    from smartcampus.evaluation import run_retrieval
    lecture, _ = make_lecture(pdf_path, settings)
    testset = {"lecture_file": str(pdf_path), "lecture_name": "networks.pdf", "questions": [
        {"id": "q1", "question": "Which protocol is connection-oriented?", "type": "keyword", "gold_pages": [3]},
        {"id": "q2", "question": "How many usable hosts are in a /24 network?", "type": "math", "gold_pages": [4]},
        {"id": "q3", "question": "What is the stock price of Apple?", "type": "out_of_scope", "gold_pages": []}]}
    path = tmp_path / "t.json"
    path.write_text(json.dumps(testset), encoding="utf-8")
    monkeypatch.setattr(run_retrieval, "load_settings",
                        lambda overrides=None: __import__("smartcampus.config", fromlist=["x"]).load_settings(
                            {"embedding_model": "hash", "retrieval": {**(overrides or {}).get("retrieval", {}), "use_reranker": False}}))
    report = run_retrieval.run(str(path), ["B0_lexical_slides", "P4_small_to_big"], progress=lambda *_: None)
    for name in ("B0_lexical_slides", "P4_small_to_big"):
        assert report["configs"][name]["overall"]["recall@4"]["mean"] == 1.0


def test_refusal_is_never_claim_checked(pdf_path, settings):
    """2026-11-27: a forced check scored "the slides do not cover X" as unfaithful and repaired it."""
    def refuse(system, user, schema, images):
        if "answer" in schema["properties"]:
            out = respond(system, user, schema, images)
            return {**out, "answer": "The provided slides do not cover JUnit.", "citations": [], "covered_by_lecture": "no"}
        return respond(system, user, schema, images)
    lecture, _ = make_lecture(pdf_path, settings)
    lecture._llms["generator"] = FakeLLM(refuse)
    checker = FakeLLM(respond)
    lecture._llms["checker"] = checker
    turn = answer(lecture, ExplanationSession(), "What is TCP?", "direct", "A", verify=True)
    assert turn["status"] == "not_covered" and turn["output"]["covered_by_lecture"] == "no"
    assert not checker.calls and "claim_check" not in turn and "content_repair" not in turn
