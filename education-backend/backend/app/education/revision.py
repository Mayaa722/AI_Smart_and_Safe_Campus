"""Revision advice after a practice quiz: where a student can read again about a weak concept (FR-EDU-22).

Code only, no AI call. It looks for the best section of each published summary or explanation.
A section covers a concept when
- its heading names the concept (for an explanation, the topic the professor typed counts as its heading), or
- it cites a slide of the concept and mentions most of the concept's words.
A slide alone is not enough: one slide often holds several concepts.
"""
import re

from app.education import ai
from app.education.models import ContentType, GeneratedEducationalContent as Content, LectureConcept
from smartcampus.text import tokens

HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*$", re.M)
GENERAL = ("overview", "key takeaways")  # they mention everything, so a section about the concept comes first
MOST = 2 / 3
NOT_COVERED = "No published summary or explanation covers this concept yet."


def words(text: str) -> set[str]:
    return {t[:-1] if len(t) > 3 and t.endswith("s") else t for t in tokens(text)}


def sections(text: str) -> list[tuple[int | None, str, str]]:
    """(number, heading, text) of each heading. Text before the first heading, or without any, has number None."""
    found = list(HEADING.finditer(text))
    first = text[:found[0].start()] if found else text
    ends = [h.start() for h in found[1:]] + [len(text)]
    return [(None, "", first)] * bool(first.strip()) + [
        (n, h.group(1), text[h.end():end]) for n, (h, end) in enumerate(zip(found, ends), 1)]


def _link(content: Content, number: int | None, heading: str, citations: list[str]) -> dict:
    return {"content_id": str(content.content_id), "content_type": content.content_type,
            "title": content.body.get("title"), "section_number": number, "section": ai.readable(heading) or None,
            "slides": ai.slides_of(citations)}


def best_section(concept: LectureConcept, content: Content) -> dict | None:
    """The section to read again. section_number None = the whole text (or its start, before any heading)."""
    wanted = words(concept.name)
    if not wanted:
        return None
    if content.content_type == ContentType.EXPLANATION.value and wanted <= words(content.body.get("title") or ""):
        return _link(content, None, "", content.citations)
    parts = sections(content.body.get("text") or "")
    best, best_score = None, None
    for number, heading, text in parts:
        citations = content.citations if len(parts) == 1 else ai.cited(text, [])
        in_heading = len(wanted & words(heading)) / len(wanted)
        in_all = len(wanted & words(f"{heading} {text}")) / len(wanted)
        same_slides = len(set(citations) & set(concept.citations))
        if in_heading < 1 and not (same_slides and in_all >= MOST):
            continue
        score = (not heading.lower().startswith(GENERAL), in_heading, in_all, same_slides)
        if best is None or score > best_score:
            best, best_score = _link(content, number, heading, citations), score
    return best


def advice(concept: LectureConcept, published: list[Content]) -> dict:
    links = [link for content in published if (link := best_section(concept, content))]
    return {"read_again": links, "message": None if links else NOT_COVERED}
