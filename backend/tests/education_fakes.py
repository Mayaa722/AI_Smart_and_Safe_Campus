"""A fake AI and a fake search service for the Education tests: no keys, no internet, no model files."""
import re

import httpx2
import pymupdf

from smartcampus.llm import FakeLLM, LLMResponse
from smartcampus.text import tokens

SLIDES = [
    ("Introduction to Networks", "Lecture 3\nDr. Example"),
    ("TCP and UDP", "TCP is a connection-oriented transport protocol that guarantees ordered delivery. "
                    "UDP is connectionless and does not guarantee delivery. Both use port numbers. " * 2),
    ("IP addressing", "IP addresses identify hosts. A /24 block contains 256 addresses, of which 254 are usable. " * 3),
    ("Wireless signals", "Multipath propagation happens when a signal reaches the receiver over several paths, "
                         "causing interference. " * 3),
]
# The texts below are what the tests look for, to prove that something is or is not shown.
SECRET_EXPLANATION = "TCP numbers every segment, so the receiver can put them in order"
SECRET_RATIONALE = "It gives no guarantee"


def pdf_bytes(slides=SLIDES) -> bytes:
    doc = pymupdf.open()
    for title, body in slides:
        page = doc.new_page(width=720, height=540)
        page.insert_text((40, 60), title, fontsize=28)
        page.insert_textbox(pymupdf.Rect(40, 90, 680, 300), body, fontsize=12)
    return doc.tobytes()


def slide_ids(text: str) -> list[str]:
    return re.findall(r'<slide id="([^"]+)"', text)


class FakeAI:
    """Answers by the schema it is asked for. Set an attribute to change one answer, or fail[kind] = error."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []  # (kind, user prompt)
        self.fail: dict[str, object] = {}       # kind -> error text (bad reply) or an exception to raise
        self.claim_label = "supported"
        self.covered = "yes"
        self.concepts = [("Transport protocols", 1), ("IP addressing", 2), ("Multipath", 3)]
        self.question_concepts = True  # False = the AI names no concept
        self.tutor_answer = "TCP keeps the order of segments"
        self.quiz_tasks: list[str] = []  # the user prompt of every quiz request

    def llms(self) -> dict:
        outer = self

        class LLM(FakeLLM):
            def generate(self, system, user, schema=None, images=None, temperature=0.0, max_output_tokens=None,
                         task=""):
                kind = outer.kind(schema)
                outer.calls.append((kind, user))
                error = outer.fail.get(kind)
                if isinstance(error, Exception):
                    raise error
                if error:
                    return LLMResponse(model="fake", provider="fake", error=error)
                return super().generate(system, user, schema, images)

        llm = LLM(self.respond)
        return {role: llm for role in ("generator", "describer", "query", "checker", "solver_2")}

    @staticmethod
    def kind(schema: dict) -> str:
        fields = schema["properties"]
        for field, kind in (("slide_type", "describe"), ("concepts", "concepts"), ("claims", "check"),
                            ("questions", "quiz"), ("body", "summary"), ("answer", "explain")):
            if field in fields:
                return "query" if "needs_lecture" in fields else kind
        return "other"

    def count(self, kind: str) -> int:
        return sum(k == kind for k, _ in self.calls)

    def respond(self, system, user, schema, images):
        ids, kind = slide_ids(user), self.kind(schema)
        repair = {"repair_notes": []} if "repair_notes" in schema["properties"] else {}
        if kind == "describe":
            return {"slide_id": ids[0], "slide_type": "content", "visual_elements": [], "description": "word " * 50,
                    "transcription": "", "tables": [], "search_terms": ["a", "b", "c"], "text_conflicts": [],
                    "unreadable": [], **repair}
        if kind == "concepts":
            return {"concepts": [{"name": name, "definition": f"About {name}.",
                                  "slide_ids": [f"{ids[0].split(':')[0]}:p{page + 1}"]}
                                 for name, page in self.concepts]}
        if kind == "summary":
            cites = " ".join(f"[{i}]" for i in ids)
            return {"title": "Networks", "body": f"## Overview\n{'Networks move data. ' * 60}{cites}\n"
                                                 f"## Key takeaways\n- TCP keeps order [{ids[0]}]",
                    "citations": ids, "uncertainties": [], **repair}
        if kind == "check":
            label = self.claim_label
            good = label == "supported"
            return {"claims": [{"claim": "TCP keeps order", "cited_ids": ids[:1], "label": label,
                                "supporting_ids": ids[:1] if good else [], "evidence_type": "text" if good else "none",
                                "quote": "image: slide" if good else "", "reason": "r"}]}
        if kind == "query":
            return {"needs_lecture": True, "questions": [{
                "standalone_question": "What does TCP guarantee?", "search_query": "TCP ordered delivery guarantee",
                "is_followup": True, "resolved": True}]}
        if kind == "explain":
            source = f" [{ids[0]}]" if ids and self.covered != "no" else ""
            return {"answer": self.tutor_answer + source, "citations": ids[:1] if source else [],
                    "covered_by_lecture": self.covered, "follow_up": "", **repair}
        if kind == "quiz":
            question = schema["properties"]["questions"]["items"]["properties"]
            count = int(re.search(r"(\d+) (?:multiple|question)", user).group(1))
            made = sum(k == "quiz" for k, _ in self.calls)
            named = question["concept_id"]["enum"][0] if "concept_id" in question and self.question_concepts else None
            if "concept_id" in question and not named:
                named = question["concept_id"]["enum"][-1]
            reasons = [SECRET_RATIONALE, "It maps addresses", "It maps names"]
            if question["distractor_rationales"]["items"].get("type") == "object":  # quiz_choice_ids (luna):
                # each reason names its wrong option's letter, given out of order on purpose
                reasons = [{"choice_id": "D", "explanation": "It maps names"},
                           {"choice_id": "B", "explanation": SECRET_RATIONALE},
                           {"choice_id": "C", "explanation": "It maps addresses"}]
            # a quote word for word from the first slide: the stricter checks of luna refuse "image: ..."
            text = re.search(rf'<slide id="{re.escape(ids[0])}"[^>]*>\s*<text>(.*?)</text>', user, re.S) if ids else None
            quote = " ".join(text.group(1).split()[:6]) if text else "image: slide"
            blueprint = {"blueprint": [{"concept": "TCP", "slide_ids": ids[:1], "bloom_level": "understand",
                                        "key_fact_quote": quote, "misconceptions": ["a", "b", "c"]}
                                       for _ in range(count)]} if "blueprint" in schema["properties"] else {}
            self.quiz_tasks.append(user)
            return {"notes": "", **repair, **blueprint, "questions": [{
                "stem": f"Which protocol keeps segments in order ({made}.{n})?",
                "options": ["The TCP protocol", "The UDP protocol", "The ARP protocol", "The DNS protocol"],
                "answer_index": 0, "bloom_level": "understand", "difficulty": "easy",
                "explanation": f"{SECRET_EXPLANATION} [{ids[0]}].",
                "distractor_rationales": reasons,
                "citations": ids[:1], **({"concept_id": named} if named else {})} for n in range(count)]}
        raise AssertionError(f"Unexpected AI request: {list(schema['properties'])}")


class FakeSearch:
    """Stands in for the search service: finds slides by shared words."""

    def __init__(self):
        self.lectures: dict[str, list[dict]] = {}
        self.sent: list[dict] = []
        self.down = False

    def request(self, method: str, path: str, body: dict) -> httpx2.Response:
        if self.down:
            raise httpx2.ConnectError("refused")
        self.sent.append(body)
        if path == "/similarity":  # meaning stands in as shared words (cosine of the word sets)
            def close(a, b):
                x, y = set(tokens(a)), set(tokens(b))
                return len(x & y) / ((len(x) * len(y)) ** 0.5 or 1)
            return httpx2.Response(200, json={"scores": [[close(t, c) for c in body["candidates"]]
                                                         for t in body["texts"]]})
        doc = path.split("/")[2]
        if method == "PUT":
            self.lectures[doc] = body["pages"]
            return httpx2.Response(200, json={"chunks": len(body["pages"])})
        if doc not in self.lectures:
            return httpx2.Response(404, json={"detail": "not indexed"})
        words = set(tokens(" ".join(body["queries"])))
        score = {p["source_id"]: len(words & set(tokens(p["text"]))) / max(1, len(words)) for p in self.lectures[doc]}
        best = sorted((s for s in score if score[s]), key=lambda s: -score[s])
        top = max(score.values(), default=0)
        return httpx2.Response(200, json={
            "query": body["queries"], "abstain": top < 0.2, "abstain_reason": "", "top_dense": top, "top_rerank": top,
            "selected": [{"source_id": s, "page": int(s.split(":p")[1]), "score": score[s], "reason": "retrieved"}
                         for s in best[:body.get("top_k") or 6]], "seconds": 0.0})
