import json

import pytest

from smartcampus import prompts, schemas
from smartcampus.checks import description_findings, question_findings, quote_in_slide, summary_findings
from smartcampus.chunking import table_parts, windows
from smartcampus.evaluation.metrics import ndcg_at_k, recall_at_k, reciprocal_rank
from smartcampus.evaluation.testset import validate_testset
from smartcampus.features.quiz import _balance_positions, grade, student_view
from smartcampus.index import BM25
from smartcampus.llm import Ledger, QuotaExceeded, parse_json
from smartcampus.retrieve import rrf
from smartcampus.structure import topic_groups
from smartcampus.text import restore_latex_escapes, restore_latex_in, tokens


def test_latex_commands_swallowed_by_json_escapes_are_restored():
    # the real case from the calculus bank: backslash + TAB + "ext"
    assert restore_latex_escapes("\\frac{\\sinh x}{\\\text{cosh} x}") == "\\frac{\\sinh x}{\\text{cosh} x}"
    assert restore_latex_escapes("$\text{a}$ and $\frac{1}{2}$, $\beta$, $\left(\right)$, $\vec{v}$") == \
        "$\\text{a}$ and $\\frac{1}{2}$, $\\beta$, $\\left(\\right)$, $\\vec{v}$"
    assert restore_latex_escapes("$a \neq b$ and $\nabla f$") == "$a \\neq b$ and $\\nabla f$"
    assert restore_latex_in({"q": ["$\tanh x$", 3]}) == {"q": ["$\\tanh x$", 3]}


def test_real_line_breaks_and_text_are_left_alone():
    text = "## Overview\nequations are shown\nunder each slide.\r\nEnd\twith 2 cols"
    assert restore_latex_escapes(text) == text  # newline outside math, CRLF, tab before a non-command
    assert restore_latex_escapes("Costs $5 today.\neach item\nuses $3") == "Costs $5 today.\neach item\nuses $3"


def test_every_prompt_loads_from_markdown():
    for name in prompts.REGISTRY:
        text = prompts.get(name)
        assert len(text) > 80, name
    assert prompts.get("quiz_A").startswith("TASK:")
    assert "SOURCES AND TRUST" in prompts.get("system")
    assert "QUIZ FOLLOW-UP" in prompts.get("explain_A") and "QUIZ FOLLOW-UP" in prompts.get("explain_B")


def test_render_fills_only_given_values():
    quiz = prompts.render(prompts.get("quiz_A"), n=5, topic="")
    assert "Write 5 multiple-choice" in quiz and "on the topic" not in quiz and "{n}" not in quiz
    quiz = prompts.render(prompts.get("quiz_A"), n=3, topic="TCP")
    assert "on the topic: TCP" in quiz
    summary = prompts.render(prompts.get("summary_A"))
    assert '"## {topic}"' in summary  # literal text for the model stays untouched


def test_schemas_are_strict():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for value in node.values():
                walk(value)
    for schema in [schemas.explanation("A"), schemas.explanation("B"), schemas.summary("B"), schemas.quiz("B"),
                   schemas.DESCRIPTION, schemas.QUERY, schemas.C1, schemas.C2, schemas.C3, schemas.C4,
                   schemas.C5, schemas.C6, schemas.quiz_item_repair("B")]:
        walk(schema)
    assert list(schemas.explanation("B")["properties"])[0] == "evidence_notes"


def test_tokens_drop_stopwords_keep_math():
    assert tokens("What is the derivative of x^2?") == ["derivative", "x", "^", "2"]
    assert "∑" in tokens("∑ x_i")


def test_bm25_and_rrf():
    bm = BM25(["tcp ports and transport", "multipath wireless signal", "ip addressing cidr"])
    assert bm.scores("wireless multipath").argmax() == 1
    fused = rrf([["a", "b"], ["b", "c"]])
    assert max(fused, key=fused.get) == "b"


def test_windows_and_tables():
    parts = windows("word " * 400, 512, 64)
    assert all(len(p) <= 512 for p in parts) and len(parts) > 3
    table = "| a | b |\n|---|---|\n" + "\n".join(f"| {i} | {i*i} |" for i in range(200))
    pieces = table_parts(table, 300)
    assert len(pieces) > 1 and all(p.startswith("| a | b |\n|---|---|") for p in pieces)


def test_topic_groups():
    pages = [{"page": i, "section": "S1" if i < 4 else "S2" if i < 9 else "S3"} for i in range(1, 13)]
    groups = topic_groups(pages, 4)
    assert len(groups) == 4 and sum(len(g) for g in groups) == 12


def test_question_code_checks():
    good = {"explanation": "TCP establishes a connection.", "stem": "Which protocol is connection-oriented?", "options": ["TCP", "UDP", "IP", "ARP"],
            "answer_index": 0, "distractor_rationales": ["x", "y", "z"], "citations": ["abcdefabcdef:p1"]}
    assert question_findings(good, {"abcdefabcdef:p1"}) == []
    bad = dict(good, options=["TCP", "All of the above", "IP", "ARP"], stem="Which is NOT a protocol?")
    issues = question_findings(bad, {"abcdefabcdef:p1"})
    assert any("Banned" in i for i in issues) and any("Negatively" in i for i in issues)
    cue = dict(good, options=["A connection-oriented protocol that guarantees ordered, reliable delivery of bytes", "UDP", "IP", "ARP"])
    assert any("length cue" in i for i in question_findings(cue, {"abcdefabcdef:p1"}))


def test_summary_and_description_checks():
    out = {"body": "## Overview\nx\n## Key takeaways\n- y", "citations": ["zzz"], "title": "t", "uncertainties": [],
           "outline": [{"heading": "h", "slide_ids": ["a"], "key_points": []}], "skipped_slides": []}
    found = summary_findings(out, {"a"}, ["a", "b"], "B")
    assert any("Unknown" in f["issue"] for f in found) and any("missing from the outline" in f["issue"] for f in found)
    desc = {"slide_id": "x", "slide_type": "content", "description": "short", "transcription": "$x",
            "tables": [{"caption": "t", "markdown": "| a | b |\n|---|---|\n| 1 |"}], "search_terms": ["a"]}
    issues = [f["issue"] for f in description_findings(desc, "y")]
    assert len(issues) == 5


def test_quote_matching_is_whitespace_insensitive():
    slide = {"text": "TCP is   connection-oriented\nand reliable", "tables": []}
    assert quote_in_slide("tcp is connection-oriented and reliable", slide)
    assert not quote_in_slide("UDP is reliable", slide)


def test_quiz_balance_grade_and_student_view():
    questions = [{"stem": f"Q{i}", "options": ["right", "w1", "w2", "w3"], "answer_index": 0,
                  "distractor_rationales": ["r1", "r2", "r3"], "explanation": "Option A is right.",
                  "citations": [], "bloom_level": "apply", "difficulty": "easy"} for i in range(8)]
    items = [{"question": q} for q in questions]
    _balance_positions(items, seed=1)
    keys = [q["answer_index"] for q in questions]
    assert sorted(keys) == [0, 0, 1, 1, 2, 2, 3, 3]
    for q in questions:
        assert q["options"][q["answer_index"]] == "right"
        assert f"Option {'ABCD'[q['answer_index']]} is right." == q["explanation"]
        wrong = [o for i, o in enumerate(q["options"]) if i != q["answer_index"]]
        assert [{"w1": "r1", "w2": "r2", "w3": "r3"}[o] for o in wrong] == q["distractor_rationales"]
    quiz = {"questions": questions}
    assert "answer_index" not in json.dumps(student_view(quiz))
    with pytest.raises(ValueError):
        grade(quiz, [0] * 7 + [None])
    answers = [q["answer_index"] for q in questions]
    answers[0] = (answers[0] + 1) % 4
    result = grade(quiz, answers)
    assert result["score"] == 7 and result["items"][0]["why_your_choice_is_wrong"] in {"r1", "r2", "r3"}


def test_retrieval_metrics():
    assert recall_at_k([3, 5, 7], [5, 9], 2) == 0.5
    assert reciprocal_rank([3, 5], [5]) == 0.5
    assert ndcg_at_k([5, 1], [5], 4) == 1.0


def test_testset_validation():
    good = {"lecture_file": "x.pdf", "questions": [{"id": "q1", "question": "What?", "type": "keyword", "gold_pages": [2]}]}
    assert validate_testset(good) == []
    bad = {"lecture_file": "x.pdf", "questions": [{"id": "q1", "question": "", "type": "nope", "gold_pages": []}]}
    assert len(validate_testset(bad)) >= 3


def test_parse_json_and_ledger(tmp_path):
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    ledger = Ledger(tmp_path / "l.json", rpm=100, rpd=2, tpm=10**9)
    ledger.reserve(10)
    ledger.reserve(10)
    with pytest.raises(QuotaExceeded):
        ledger.reserve(10)


def test_quote_matching_tolerates_bullets_line_breaks_and_skipped_lines():
    slide = {"text": "Example: Wi-Fi\n\u2022\nCSMA/CA Protocol\n\u2022\nCarrier Sense\n\u2022\nTransmitter sends request-\nto-send (RTS)"}
    assert quote_in_slide("CSMA/CA Protocol\nTransmitter sends request-to-send (RTS)", slide)
    assert not quote_in_slide("CSMA/CD Protocol\nCarrier Sense", slide)  # one line is not on the slide
    assert not quote_in_slide("A\nC", {"text": "A B C"})  # only very short, non-adjacent fragments: not enough evidence


def test_check_without_countable_claims_is_unscored_not_verified():
    from smartcampus.verify import claims_flagged, claims_unscored
    check = {"ok": True, "faithfulness": None, "counts": {"contradicted": 0}}
    assert claims_unscored(check) and not claims_flagged(check, 0.9)
    assert not claims_unscored({"ok": True, "faithfulness": 1.0, "counts": {"contradicted": 0}})
    assert not claims_unscored({"ok": False, "error": "x"})


def test_scope_statements_are_reported_not_scored():
    from types import SimpleNamespace
    from smartcampus.verify import claim_check
    slide = {"source_id": "abcdefabcdef:p10", "page": 10, "text": "EC2 Pricing Models\n3. Spot Instances"}
    claims = [
        {"claim": "The slides do not say which model is cheapest.", "cited_ids": [], "label": "scope_statement",
         "supporting_ids": [], "evidence_type": "none", "quote": "", "reason": "Not covered."},
        {"claim": "Spot Instances are an EC2 pricing model.", "cited_ids": ["abcdefabcdef:p10"], "label": "supported",
         "supporting_ids": ["abcdefabcdef:p10"], "evidence_type": "text", "quote": "Spot Instances", "reason": ""}]
    llm = SimpleNamespace(generate=lambda *a, **k: SimpleNamespace(ok=True, parsed={"claims": claims}, model="fake", error=None))
    check = claim_check(llm, "Cloud", [slide], "answer text", "explanation")
    assert check["faithfulness"] == 1.0 and check["scope_statements"] == 1


def test_why_questions_are_searched_as_written_but_references_are_rewritten():
    from smartcampus.query import needs_rewrite
    assert not needs_rewrite("Why is cosh^2 x - sinh^2 x always equal to 1?", [], None)
    assert needs_rewrite("and what about sech x?", [], None)
    assert needs_rewrite("what examples of those does the lecture give?", [{"role": "student", "content": "x"}], None)


def test_a_rewritten_question_is_always_searched():
    from types import SimpleNamespace
    from smartcampus.query import prepare_queries
    q = {"standalone_question": "What is the confidence of credit_good -> home_owner?",
         "search_query": "confidence of the rule credit_good to home_owner", "is_followup": True, "resolved": True}
    def llm_returning(parsed):
        return SimpleNamespace(generate=lambda *a, **k: SimpleNamespace(ok=True, parsed=parsed, error=None))
    doc = {"name": "Big data", "pages": []}
    history = [{"role": "student", "content": "What is the confidence of home_owner -> credit_good?"}]
    assert prepare_queries(llm_returning({"needs_lecture": False, "questions": [q]}), doc, "and the other direction?", history)["needs_lecture"]
    thanks = prepare_queries(llm_returning({"needs_lecture": False, "questions": []}), doc, "thanks!", history)
    assert thanks["needs_lecture"] is False


def _c1_reply(**claim):
    base = {"claim": "Ambiguous requirements cause trouble.", "cited_ids": ["acc50e4530db:p11"],
            "supporting_ids": ["acc50e4530db:p11"], "evidence_type": "text",
            "quote": "Ambiguous requirements may be interpreted in different ways", "label": "supported"}
    base.update(claim)
    return json.dumps({"claims": [{k: v for k, v in base.items() if v is not None}]})


def test_a_reply_missing_only_the_reason_is_salvaged():
    # Groq gpt-oss-120b on software q2 (2026-12-01): every claim complete except "reason", rejected twice
    from smartcampus.llm import _salvage_missing_reasons
    fixed = _salvage_missing_reasons(_c1_reply(), schemas.C1)
    assert fixed is not None
    claim = json.loads(fixed)["claims"][0]
    assert claim["reason"] == "" and claim["label"] == "supported"


def test_a_reply_missing_anything_else_is_not_salvaged():
    from smartcampus.llm import _salvage_missing_reasons
    assert _salvage_missing_reasons(_c1_reply(label=None), schemas.C1) is None      # label missing
    assert _salvage_missing_reasons(_c1_reply(label="maybe"), schemas.C1) is None   # invalid label
    assert _salvage_missing_reasons("not json", schemas.C1) is None
    assert _salvage_missing_reasons(None, schemas.C1) is None


def test_groq_format_error_keeps_the_rejected_json():
    from smartcampus.llm import _FormatError, _raise_for_status

    class FakeResponse:
        status_code, headers = 400, {}
        text = '{"error": {"code": "json_validate_failed", "failed_generation": "{\\"claims\\": []}"}}'

        def json(self):
            return json.loads(self.text)

    with pytest.raises(_FormatError) as info:
        _raise_for_status(FakeResponse(), "key")
    assert info.value.failed_generation == '{"claims": []}'


def test_latex_with_single_backslashes_in_json_is_parsed():
    # judge on calculus q02 (2026-12-01): "\sinh", "\cosh", "\ln" in a JSON string made the whole reply invalid
    raw = r'{"quote": "\sinh x = \frac{e^x - e^{-x}}{2}, \cosh 0 = 1, \ln e = 1, \underline{y}"}'
    expected = r"\sinh x = \frac{e^x - e^{-x}}{2}, \cosh 0 = 1, \ln e = 1, \underline{y}"
    assert restore_latex_in(parse_json(raw))["quote"] == expected


def test_valid_json_escapes_are_left_alone():
    raw = r'{"a": "line\nbreak \"q\" \u00e9 back\\slash"}'
    assert parse_json(raw)["a"] == 'line\nbreak "q" \u00e9 back\\slash'
    with pytest.raises(json.JSONDecodeError):
        parse_json('{"a": broken')


def test_a_cut_off_judge_reply_is_retried_with_more_room_before_splitting():
    # calculus q06 (2026-12-03): the judge's reasoning used its whole output budget, the answer was then checked in
    # halves without context. Now the whole answer is first retried once with the model's larger output limit.
    from smartcampus.llm import LLMResponse
    from smartcampus.verify import _claims_piece
    slide = {"source_id": "abcdefabcdef:p9", "page": 9, "title": "Identity", "text": "cosh2 x - sinh2 x = 1"}
    claim = {"claim": "cosh^2 x - sinh^2 x = 1", "cited_ids": ["abcdefabcdef:p9"], "label": "supported",
             "supporting_ids": ["abcdefabcdef:p9"], "evidence_type": "text", "quote": "cosh2 x - sinh2 x = 1", "reason": ""}

    class Judge:
        spec = {"model": "judge", "max_output_tokens": 8192, "max_output_tokens_limit": 32768}
        def __init__(self): self.sizes = []
        def generate(self, system, user, schema=None, images=None, temperature=0.0, max_output_tokens=None, task=""):
            self.sizes.append(max_output_tokens)
            if not max_output_tokens:  # the normal request is cut off by the reasoning
                return LLMResponse(model="judge", provider="x", error="Incomplete output (finish reason: length)")
            return LLMResponse(model="judge", provider="x", parsed={"claims": [claim]}, text="{}")

    judge = Judge()
    part = _claims_piece(judge, "Calculus", [slide], "cosh^2 x - sinh^2 x = 1 [abcdefabcdef:p9]. It always holds.", "explanation")
    assert part["ok"] and len(part["claims"]) == 1
    assert judge.sizes == [None, 32768]  # one normal request, one bigger retry, no split into halves


def test_openrouter_daily_limit_resets_at_midnight_utc(tmp_path):
    # OpenRouter's free-model quota is per UTC day, not a rolling 24 hours (2026-12-03)
    day = 20 * 86400                                    # some 00:00 UTC
    rows = [[day - 3600, 1], [day - 60, 1], [day + 600, 1], [day + 7200, 1]]
    utc = Ledger(tmp_path / "a.json", 10, 2, 10**9, daily_reset="utc")
    rolling = Ledger(tmp_path / "b.json", 10, 2, 10**9)
    assert utc.day_count(rows, day + 7300) == 2         # only today's two requests count
    assert rolling.day_count(rows, day + 7300) == 4     # rolling: everything in the last 24 h
