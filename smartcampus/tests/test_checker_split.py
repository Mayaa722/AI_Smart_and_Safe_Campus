"""A long summary is checked in pieces that fit the checker's per-request limit."""
import json

import pytest
import requests

from smartcampus import verify
from smartcampus.checks import inline_citations
from smartcampus.llm import FakeLLM, LLMResponse, QuotaExceeded, _raise_for_status, estimate_tokens


def _slides(n):
    return [{"source_id": f"abcdef123456:p{i}", "page": i, "text": f"Slide {i} fact. " + "filler words " * 300,
             "description": "", "visual": ""} for i in range(1, n + 1)]


def _respond(system, user, schema, images):
    sentences = user.split('<candidate type="summary">')[1].split("</candidate>")[0]
    claims = []
    for ident in inline_citations(sentences):
        claims.append({"claim": ident, "cited_ids": [ident], "label": "supported", "supporting_ids": [ident],
                       "evidence_type": "text", "quote": "", "reason": ""})
    return {"claims": claims}


def test_long_candidate_is_split_and_every_request_fits():
    slides = _slides(8)
    candidate = " ".join(f"Point {i} is explained [abcdef123456:p{i}]." for i in range(1, 9))
    fake = FakeLLM(_respond, name="small-checker")
    fake.spec.update({"max_input_tokens": 2400, "tpm": 4000, "max_output_tokens": 1000})
    budget = verify.input_budget(fake)
    check = verify.claim_check(fake, "Lecture", slides, candidate, "summary")
    assert check["ok"] and check["parts"] > 1
    assert check["n_claims"] == 8 and check["faithfulness"] == 1.0  # nothing lost or double-counted
    assert all(estimate_tokens(c["system"], c["user"]) <= budget for c in fake.calls)


class RefusesLargeInput(FakeLLM):
    """Like the real client: a request over the input limit is refused before it is sent."""
    def generate(self, system, user, schema=None, max_output_tokens=None, **kwargs):
        if estimate_tokens(system, user) > self.spec["max_input_tokens"]:
            return LLMResponse(model=self.name, provider="fake", error="Input too large for small-checker")
        self.sizes = [*getattr(self, "sizes", []), max_output_tokens]
        return super().generate(system, user, schema, **kwargs)


def test_one_sentence_citing_many_slides_is_checked_without_the_image_descriptions():
    slides = [{**s, "description": {"slide_type": "content", "description": "A long picture text. " * 200,
                                    "visual_elements": []}} for s in _slides(4)]
    candidate = "All of it [" + ", ".join(s["source_id"] for s in slides) + "]."
    fake = RefusesLargeInput(_respond, name="small-checker")
    fake.spec.update({"max_input_tokens": 6000, "tpm": 8000, "max_output_tokens": 4096})
    check = verify.claim_check(fake, "Lecture", slides, candidate, "summary")
    assert check["ok"] and check["n_claims"] == 4 and fake.sizes == [2048]
    assert "filler words" in fake.calls[0]["user"] and "picture text" not in fake.calls[0]["user"]


class CutsOffLongReplies(FakeLLM):
    """Like the real checker: a reply about more than one sentence is sometimes cut off."""
    def generate(self, system, user, schema=None, **kwargs):
        text = user.split('<candidate type="summary">')[1].split("</candidate>")[0]
        if len(verify._sentences(text)) > 1:
            self.calls.append({"user": user})
            return LLMResponse(model=self.name, provider="fake", error="Incomplete output (finish reason: length)")
        return super().generate(system, user, schema, **kwargs)


def test_cut_off_reply_is_checked_in_halves():
    slides = _slides(4)
    candidate = " ".join(f"Point {i} [abcdef123456:p{i}]." for i in range(1, 5))
    check = verify.claim_check(CutsOffLongReplies(_respond), "Lecture", slides, candidate, "summary")
    assert check["ok"] and check["n_claims"] == 4 and check["faithfulness"] == 1.0


def test_gemini_daily_limit_is_recognised_beyond_the_first_400_characters():
    body = {"error": {"code": 429, "message": "You exceeded your current quota. " + "x" * 500,
                      "details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}
    response = requests.Response()
    response.status_code, response._content = 429, json.dumps(body).encode()
    response.headers["content-type"] = "application/json"
    with pytest.raises(QuotaExceeded):
        _raise_for_status(response, "key")


def test_grouped_citations_are_read():
    text = "A [abcdef123456:p4, abcdef123456:p5]. B [abcdef123456:p6; abcdef123456:p7]. C [abcdef123456:p8]."
    assert inline_citations(text) == [f"abcdef123456:p{i}" for i in (4, 5, 6, 7, 8)]


def test_split_sends_the_slides_a_grouped_citation_names():
    """2026-11-26 bug: '[id1, id2]' was read as 'no citation', so the sentence was checked against a
    neighbour's slides and wrongly marked not supported."""
    slides = _slides(8)
    candidate = (" ".join(f"Point {i} [abcdef123456:p{i}]." for i in range(1, 7))
                 + " Points 7 and 8 together [abcdef123456:p7, abcdef123456:p8].")
    fake = FakeLLM(_respond, name="small-checker")
    fake.spec.update({"max_input_tokens": 2400, "tpm": 4000, "max_output_tokens": 1000})
    verify.claim_check(fake, "Lecture", slides, candidate, "summary")
    call = next(c for c in fake.calls if "Points 7 and 8" in c["user"])
    assert 'abcdef123456:p7"' in call["user"] and 'abcdef123456:p8"' in call["user"]


def test_short_candidate_is_one_request():
    slides = _slides(2)
    fake = FakeLLM(_respond)  # no limits in its spec
    check = verify.claim_check(fake, "Lecture", slides, "A [abcdef123456:p1]. B [abcdef123456:p2].", "summary")
    assert check["parts"] == 1 and len(fake.calls) == 1


def test_summary_that_stops_early_is_flagged():
    """2026-11-26: the big data summary cited nothing after slide 22 of 86."""
    from smartcampus.checks import coverage_findings
    ids = [f"abcdef123456:p{i}" for i in range(1, 21)]
    early = " ".join(f"Point [abcdef123456:p{i}]." for i in range(1, 9))
    found = coverage_findings(early, ids)
    assert [f["issue"] for f in found] == ["Part of the lecture not covered"] * 2
    assert found[0]["slide_ids"][0] == "abcdef123456:p11" and found[1]["slide_ids"][-1] == "abcdef123456:p20"
    spread = "A [abcdef123456:p2]. B [abcdef123456:p7, abcdef123456:p12]. C [abcdef123456:p19]."
    assert coverage_findings(spread, ids) == []
    assert coverage_findings("A [abcdef123456:p1].", ids[:5]) == []  # too few slides to split
