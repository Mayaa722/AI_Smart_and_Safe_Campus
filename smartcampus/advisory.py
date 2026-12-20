"""Local advisory checks. Never feed results back into a writer or research judge."""
from functools import lru_cache
from .checks import CITATION, inline_citations
from .local_checker import Checker


@lru_cache(maxsize=1)
def local_model():
    return Checker()


def inspect_record(lecture, record, model):
    output = record.get("output") or {}
    rows = []
    pages = {p["source_id"]: p for p in lecture.document["pages"]}

    def inspect(text, allowed, fallback=()):
        for line in text.splitlines():
            if not line.strip():
                continue
            ids = set(inline_citations(line) or fallback)
            claim = CITATION.sub("", line).strip()
            if len(ids) != 1 or not ids <= allowed or not ids <= pages.keys() or not claim:
                rows.append(dict(decision="review", reason="Needs a single valid citation"))
                continue
            source = next(iter(ids))
            rows.append(dict(source=source, **model.check(pages[source], claim)))

    if "questions" in record:
        for question in record["questions"]:
            ids = question.get("citations", [])
            inspect(question.get("explanation", ""), set(ids), ids)
    elif output.get("covered_by_lecture") != "no":
        inspect(output.get("body") or output.get("answer") or "",
                set(record.get("evidence_slides", [])))
    return dict(advisory=True, checks=rows, review=sum(r["decision"] != "entailment" for r in rows))
