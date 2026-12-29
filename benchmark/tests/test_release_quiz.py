"""Release-specific contracts for quiz generation, validation and grading."""
import json

import pytest
from jsonschema import ValidationError, validate

from test_pipeline import make_lecture, respond
from smartcampus import prompts, schemas
from smartcampus.config import load_settings
from smartcampus.features import quiz
from smartcampus.features.explain import ExplanationSession, answer
from smartcampus.features.summary import summarize
from smartcampus.llm import FakeLLM


def test_release_routes_and_grades(pdf_path, settings, monkeypatch):
    monkeypatch.setattr("requests.sessions.Session.request",
                        lambda *_a, **_k: pytest.fail("Offline test attempted network access"))
    profile = load_settings()
    settings.update(prompt_version=profile["prompt_version"], quiz_prompt_version=profile["quiz_prompt_version"],
                    quiz_choice_ids=profile["quiz_choice_ids"])
    lecture, _ = make_lecture(pdf_path, settings)
    assert profile["models"]["generator"] == "gpt-6-luna"

    def writer(system, user, schema, images):
        output = respond(system, user, schema, images)
        if "questions" in output:
            assert schema == schemas.quiz("B", choice_ids=True)
            assert prompts.QUIZ_CHOICE_ID_RULE in user
            for question in output["questions"]:
                question["distractor_rationales"] = [
                    {"choice_id": choice, "explanation": "Reason for " + question["options"]["ABCD".index(choice)]}
                    for choice in "DCB"
                ]
        elif "answer" in output:
            assert schema == schemas.explanation("A")
        elif "body" in output:
            assert schema == schemas.summary("A")
        validate(output, schema)
        return output

    fake = FakeLLM(writer, name="gpt-6-luna")
    lecture._llms["generator"] = fake
    assert answer(lecture, ExplanationSession(), "What is TCP?", verify=False)["version"] == "A"
    assert summarize(lecture, verify=False)["version"] == "A"
    result = quiz.generate(lecture, 4, verify=False)
    assert result["version"] == "B" and len(result["questions"]) == 4
    assert all("answer_index" not in item for item in quiz.student_view(result))
    answers = [next(i for i, option in enumerate(item["options"]) if option.startswith("wrong"))
               for item in result["questions"]]
    feedback = quiz.grade(result, answers)
    for question, chosen, item in zip(result["questions"], answers, feedback["items"]):
        assert item["why_your_choice_is_wrong"] == "Reason for " + question["options"][chosen]
        assert item["explanation"] == question["explanation"]


@pytest.mark.parametrize("choice_ids", ["ABCD", "BBC", "ABD", "BCX"])
def test_invalid_choice_mappings_do_not_release(choice_ids):
    question = {
        "stem": "Which protocol provides a connection?",
        "options": ["TCP", "UDP", "ICMP", "IP"],
        "answer_index": 0,
        "bloom_level": "understand", "difficulty": "easy",
        "explanation": "TCP provides a connection.", "citations": ["abcdefabcdef:p1"],
        "distractor_rationales": [{"choice_id": choice, "explanation": choice} for choice in choice_ids],
    }
    if choice_ids in ("ABCD", "BCX"):
        with pytest.raises(ValidationError):
            validate(question, schemas.CHOICE_QUESTION)
    else:
        validate(question, schemas.CHOICE_QUESTION)
    old = json.dumps(question)
    canonical = quiz.canonical_question(question)
    assert "Needs one distractor rationale per wrong option" in quiz.question_findings(canonical, set(question["citations"]))
    assert json.dumps(question) == old
