"""Question bank: build, resume after a daily limit, near-duplicates, staleness, drawing quizzes."""
import copy

from test_pipeline import QuotaLLM, make_lecture, respond

from smartcampus.features import bank
from smartcampus.features import quiz as quiz_feature
from smartcampus.llm import FakeLLM, QuotaExceeded


WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet"]


def distinct(system, user, schema, images):
    """The shared fake model, but every generated question uses its own words (the test tokenizer
    ignores single digits, so "page 3" and "page 5" questions would really be near-duplicates)."""
    out = respond(system, user, schema, images)
    if "questions" in schema["properties"]:
        page = int(out["questions"][0]["citations"][0].split(":p")[1])
        for i, q in enumerate(out["questions"]):
            word = f"{WORDS[page % 10]}{WORDS[i % 10]}"
            q["stem"] = f"Which statement about {word} is correct?"
            q["options"] = [f"right {word}", f"wrong {word} one", f"wrong {word} two", f"wrong {word} three"]
    return out


def fresh(pdf_path, settings, threshold=0.9, **quiz_bank):
    """A lecture with no bank on disk (tests share one runs folder and the same doc_id).
    Returns (lecture, generator fake, checker fake)."""
    settings = copy.deepcopy(settings)
    settings["quiz"]["bank"] = {**settings["quiz"].get("bank", {}), "near_duplicate_threshold": threshold, **quiz_bank}
    lecture, fake = make_lecture(pdf_path, settings)
    generator = FakeLLM(distinct)
    lecture._llms["generator"] = generator
    for path in lecture.folder.glob("bank*.json"):
        path.unlink()
    return lecture, generator, fake


class QuotaAfter(FakeLLM):
    """Answers `ok_calls` requests, then reports the daily limit (like a real provider)."""
    def __init__(self, respond, ok_calls):
        super().__init__(respond, name="fake")
        self.ok_calls, self.n = ok_calls, 0

    def generate(self, *args, **kwargs):
        self.n += 1
        if self.n > self.ok_calls:
            raise QuotaExceeded("Provider daily quota reached: TPD")
        return super().generate(*args, **kwargs)


def test_build_checks_every_question_and_is_ready(pdf_path, settings):
    lecture, _, fake = fresh(pdf_path, settings)
    result = bank.build(lecture, "A", progress=lambda *_: None)
    assert result["complete"] and result["ready"] and not result["stale"] and result["stopped"] is None
    saved = bank.load(lecture)
    assert len(saved["items"]) == saved["target"] == len(lecture.content_pages())
    assert all(it["status"] == "verified" and it["checks"]["solves"] for it in saved["items"])
    assert all("base_user" not in it for it in saved["items"])  # stored once per group, not per item
    assert sum(c["task"] == "C3" for c in fake.calls) == 2 * len(saved["items"])  # two blind solvers each


def test_build_resumes_after_daily_limit_without_redoing_work(pdf_path, settings):
    lecture, generator, _ = fresh(pdf_path, settings)
    lecture._llms["checker"] = QuotaAfter(respond, ok_calls=2)  # C3 + C4 for question 1, then the limit
    first = bank.build(lecture, "A", progress=lambda *_: None)
    total = len(lecture.content_pages())
    assert first["stopped"] and not first["complete"]
    assert first["counts"] == {"verified": 1, "pending": total - 1}
    generations = sum(c["task"] == "quiz" for c in generator.calls)
    lecture._llms["checker"] = FakeLLM(respond)  # next day: quota is back
    second = bank.build(lecture, "A", progress=lambda *_: None)
    assert second["complete"] and second["counts"] == {"verified": total}
    assert sum(c["task"] == "quiz" for c in generator.calls) == generations  # questions were not rewritten


def test_near_duplicates_are_skipped_before_checking(pdf_path, settings):
    def same_question(system, user, schema, images):  # the same idea in slightly different words
        out = respond(system, user, schema, images)
        if "questions" in schema["properties"]:
            page = int(out["questions"][0]["citations"][0].split(":p")[1])
            for i, q in enumerate(out["questions"]):
                q["stem"] = f"What does TCP guarantee for transport {WORDS[page % 10]}{WORDS[i]}?"
                q["options"] = ["right ordered delivery", "wrong no ports", "wrong no connection", "wrong broadcast"]
        return out
    lecture, _, _ = fresh(pdf_path, settings, threshold=0.8)
    checker = FakeLLM(same_question)
    lecture._llms.update(generator=FakeLLM(same_question), checker=checker)
    bank.build(lecture, "A", progress=lambda *_: None)
    items = bank.load(lecture)["items"]
    dups = [it for it in items if it["status"] == "duplicate"]
    assert len(dups) == len(items) - 1 and all(d["duplicate_of"] == items[0]["id"] for d in dups)
    assert sum(c["task"] == "C4" for c in checker.calls) == 1  # only the first one was checked


def test_raising_threshold_reopens_and_checks_former_duplicates(pdf_path, settings):
    lecture, generator, checker = fresh(pdf_path, settings, threshold=0.0)  # everything after the first is a "duplicate"
    bank.build(lecture, "A", progress=lambda *_: None)
    assert bank.status(lecture)["counts"]["duplicate"] == len(lecture.content_pages()) - 1
    lecture.settings["quiz"]["bank"]["near_duplicate_threshold"] = 0.999  # raised: none of them is a real duplicate
    result = bank.build(lecture, "A", progress=lambda *_: None)
    assert result["counts"] == {"verified": len(lecture.content_pages())} and result["complete"]


def test_unchecked_questions_are_retried_on_next_build(pdf_path, settings):
    from test_pipeline import BrokenLLM
    lecture, _, _ = fresh(pdf_path, settings)
    lecture._llms["checker"] = BrokenLLM(respond)  # e.g. output cut off: an error, not a verdict
    first = bank.build(lecture, "A", progress=lambda *_: None)
    total = len(lecture.content_pages())
    assert first["counts"] == {"unchecked": total} and not first["ready"]  # unchecked is never served
    lecture._llms["checker"] = FakeLLM(respond)
    second = bank.build(lecture, "A", progress=lambda *_: None)
    assert second["counts"] == {"verified": total}
    items = bank.load(lecture)["items"]
    assert all(it["previous_attempts"][0]["status"] == "unchecked" for it in items)
    assert all(it["question"] == it["generated_question"] for it in items)  # retried from the first version


def test_bank_goes_stale_when_prompt_version_changes(pdf_path, settings):
    lecture, _, _ = fresh(pdf_path, settings)
    bank.build(lecture, "A", progress=lambda *_: None)
    assert bank.status(lecture, "A")["ready"] and bank.status(lecture, "B")["stale"]
    rebuilt = bank.build(lecture, "B", progress=lambda *_: None)
    assert rebuilt["version"] == "B" and rebuilt["ready"]
    assert list(lecture.folder.glob("bank_stale_*.json")), "the old bank is archived, not deleted"


def test_draw_quiz_spread_no_repeats_topic_and_grading(pdf_path, settings, monkeypatch):
    lecture, _, _ = fresh(pdf_path, settings)
    bank.build(lecture, "A", progress=lambda *_: None)
    total = bank.status(lecture)["served"]
    first = bank.draw(lecture, 2, seed=1)
    assert len(first["questions"]) == 2 and first["source"] == "bank" and first["repeats"] == 0
    groups = {it["group"] for it in bank.load(lecture)["items"] if it["id"] in first["bank_item_ids"]}
    assert len(groups) == 2, "a 2-question quiz takes one question from each topic group"
    second = bank.draw(lecture, total, exclude=set(first["bank_item_ids"]), seed=2)
    assert not set(second["bank_item_ids"][: total - 2]) & set(first["bank_item_ids"])  # unseen first
    assert second["repeats"] == 2 and len(second["questions"]) == total  # then repeats, counted
    view = quiz_feature.student_view(first)
    assert all("answer_index" not in q for q in view)
    assert quiz_feature.grade(first, [q["answer_index"] for q in first["questions"]])["score"] == 2
    on_topic = bank.draw(lecture, 5, topic="connection-oriented transport protocol ports")
    found = {s["source_id"] for s in lecture.retriever.search("connection-oriented transport protocol ports")["selected"]}
    assert on_topic["questions"] and all(set(q["citations"]) & found for q in on_topic["questions"])
    # the offline test retriever has no reranker, so simulate the evidence gate refusing a topic
    monkeypatch.setattr(lecture.retriever, "search", lambda query, **kw: {
        "selected": [], "abstain": True, "abstain_reason": "not covered by the lecture"})
    off_topic = bank.draw(lecture, 5, topic="What is the closing price of Apple stock?")
    assert off_topic["questions"] == [] and off_topic["available"] == 0 and off_topic["topic_note"]


def test_withheld_bank_questions_are_never_served(pdf_path, settings):
    from test_pipeline import _replacement_world
    lecture, _, _ = fresh(pdf_path, settings)
    world = _replacement_world(replacement_passes=False)
    lecture._llms.update(generator=FakeLLM(world), checker=FakeLLM(world))
    bank.build(lecture, "A", progress=lambda *_: None)
    state = bank.status(lecture)
    assert state["served"] == 0 and not state["ready"] and state["counts"]["withheld"] >= 1
    assert bank.draw(lecture, 5)["questions"] == []


def test_quota_during_generation_pauses_build(pdf_path, settings):
    lecture, _, _ = fresh(pdf_path, settings)
    lecture._llms["generator"] = QuotaLLM(respond)
    result = bank.build(lecture, "A", progress=lambda *_: None)
    assert result["stopped"] and result["groups_left"] == len(bank.load(lecture)["groups"])
