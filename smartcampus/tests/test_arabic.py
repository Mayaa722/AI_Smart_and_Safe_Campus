"""Dalil in Arabic (Maya, 2 January 2027): the search query in the lecture's language. No model, no call."""
from smartcampus.features.explain import NOT_COVERED, NOT_COVERED_AR, not_covered
from smartcampus.query import needs_rewrite
from smartcampus.text import document_language, language_of


def test_the_language_of_a_question():
    assert language_of("What does dropout do?") == "English"
    assert language_of("يعني إيه الـ dropout وبيتقفل إمتى؟") == "Arabic"
    assert language_of("الـ learning rate") == "Arabic"  # Arabic words with English terms
    assert language_of("12 + 5 = ?") == "English"


def test_an_english_first_question_on_an_english_lecture_is_searched_as_before():
    assert not needs_rewrite("Why did ReLU become the default?", [], None, "English")
    assert needs_rewrite("What is TCP? And UDP?", [], None, "English")  # as before: two questions


def test_a_question_in_another_language_always_goes_through_the_query_step():
    assert needs_rewrite("لو الـ learning rate كبير أوي بيحصل إيه؟", [], None, "English")
    assert needs_rewrite("What is a neuron?", [], None, "Arabic")


def test_the_arabic_question_mark_counts_like_a_question_mark():
    assert needs_rewrite("إيه ده؟ وإيه ده؟", [], None, "Arabic")
    assert not needs_rewrite("إيه هو الـ dropout؟", [], None, "Arabic")


def test_the_lectures_language_comes_from_its_pages():
    assert document_language({"pages": [{"text": "Neural networks and training"}]}) == "English"
    assert document_language({"pages": [{"text": "الشبكات العصبية والتدريب"}]}) == "Arabic"


def test_not_covered_is_a_fixed_sentence_in_the_language_of_the_question():
    assert not_covered("How does BERT work?") == NOT_COVERED
    assert not_covered("إزاي أعمل fine-tuning لموديل BERT؟") == NOT_COVERED_AR


def test_a_short_search_query_is_kept_only_across_languages():
    # gemini gave only "dropout" for an Egyptian Arabic question (real test, 2 January 2027)
    from types import SimpleNamespace
    from smartcampus.query import prepare_queries

    def llm_returning(query):
        parsed = {"needs_lecture": True, "questions": [{"standalone_question": "What is dropout?",
                                                        "search_query": query, "is_followup": False,
                                                        "resolved": True}]}
        return SimpleNamespace(generate=lambda *a, **k: SimpleNamespace(ok=True, parsed=parsed, error=None))
    doc = {"name": "Deep learning", "pages": [{"text": "Dropout switches off neurons during training"}]}
    arabic = prepare_queries(llm_returning("dropout"), doc, "يعني إيه الـ dropout وبيتقفل إمتى؟", [])
    assert arabic["used_model"] and arabic["questions"][0]["search_query"] == "dropout"
    english = prepare_queries(llm_returning("dropout"), doc, "What is dropout?", [], force=True)
    assert not english["used_model"] and english["error"] == "rewrite failed code checks"  # as before
