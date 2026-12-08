"""When the evidence gate abstains, an unsure question is rewritten and searched again (2026-11-26)."""
from smartcampus.features.explain import gate_retry
from smartcampus.llm import FakeLLM


def _result(abstain, dense, rerank):
    return {"selected": [{"source_id": "abcdef123456:p20", "page": 20, "score": rerank, "reason": "retrieved"}],
            "abstain": abstain, "abstain_reason": "low" if abstain else "", "top_dense": dense, "top_rerank": rerank}


class Retriever:
    def __init__(self, second):
        self.second, self.queries = second, []

    def search_many(self, queries):
        self.queries.append(queries)
        return self.second


class Lecture:
    def __init__(self, second, rewrite=None):
        self.settings = {"retrieval": {"gate_retry": True, "gate_unsure_min_dense": 0.40}}
        self.retriever = Retriever(second)
        self.document = {"name": "Cloud", "pages": [{"section": "AWS Auto Scaling"}]}
        self.query_llm = FakeLLM(lambda *a: rewrite or {"needs_lecture": True, "questions": [
            {"standalone_question": "How does AWS handle sudden traffic increases?",
             "search_query": "AWS Auto Scaling dynamic scaling traffic demand", "is_followup": False, "resolved": True}]})

    def llm(self, role):
        assert role == "query"
        return self.query_llm


def test_clearly_unrelated_question_is_refused_without_a_rewrite():
    lec = Lecture(_result(False, 0.7, 0.9))
    outcome, rewritten, _, log = gate_retry(lec, "Docker vs Kubernetes?", [], _result(True, 0.30, 0.001))
    assert outcome == "refuse" and rewritten is None and not lec.query_llm.calls and not lec.retriever.queries


def test_reworded_question_passes_after_rewrite():
    lec = Lecture(_result(False, 0.73, 0.43))
    outcome, rewritten, retrieval, log = gate_retry(
        lec, "How does AWS keep an application responsive when traffic suddenly jumps?", [], _result(True, 0.62, 0.005))
    assert outcome == "passed_after_rewrite" and retrieval["top_rerank"] == 0.43
    assert lec.retriever.queries == [["AWS Auto Scaling dynamic scaling traffic demand"]]
    assert log["rewrite"]["used_model"] and log["first_top_rerank"] == 0.005


def test_still_unsure_after_rewrite_goes_to_the_generator():
    lec = Lecture(_result(True, 0.5, 0.01))
    outcome, rewritten, retrieval, _ = gate_retry(lec, "How do I set up VPC peering?", [], _result(True, 0.53, 0.001))
    assert outcome == "unsure" and rewritten is not None and retrieval["top_dense"] == 0.5
