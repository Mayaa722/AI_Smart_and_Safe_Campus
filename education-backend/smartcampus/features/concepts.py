"""Feature: the main concepts of a lecture, extracted once (one request, no repair)."""
from __future__ import annotations

from .. import prompts, schemas
from ..evidence import feature_input
from ..text import squash
from .summary import fit_slides


def extract_concepts(lecture) -> tuple[list[dict], str | None]:
    """Returns (concepts, error). Concepts without a real slide, and repeated names, are dropped."""
    generator = lecture.llm("generator")
    slides, _ = fit_slides(lecture.name, lecture.content_pages(), lecture.settings["summary"]["max_evidence_chars"])
    if not slides:
        return [], "The lecture has no content slides."
    response = generator.generate(prompts.get("system"), feature_input(lecture.name, slides, prompts.get("concepts")),
                                  schema=schemas.CONCEPTS, task="concepts")
    if not response.ok:
        return [], response.error
    known, seen, concepts = {s["source_id"] for s in slides}, set(), []
    for c in response.parsed["concepts"]:
        name, ids = c["name"].strip()[:200], [i for i in dict.fromkeys(c["slide_ids"]) if i in known]
        if name and c["definition"].strip() and ids and squash(name) not in seen:
            seen.add(squash(name))
            concepts.append({"name": name, "definition": c["definition"].strip(), "slide_ids": ids})
    return concepts[:12], None if concepts else "No usable concept was returned."
