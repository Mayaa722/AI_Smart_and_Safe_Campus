"""Revision advice after a practice quiz (FR-EDU-22), and the 50 MB upload limit."""
import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.config import Settings, settings
from app.education.models import Enrollment, GeneratedEducationalContent as Content, LectureConcept
from app.education.revision import NOT_COVERED, best_section, sections
from smartcampus import ingest
from tests.test_education import (PROF, STUD, campus, fake_ai, make_content, publish, published, quiz,  # noqa: F401
                                  ready, search, take, upload)

P = "0123456789ab:p"


def concept(name, *slides):
    return LectureConcept(concept_id=uuid.uuid4(), name=name, definition="", citations=[f"{P}{n}" for n in slides])


def content(text, kind="SUMMARY", title="Networks", slides=(1, 2, 3)):
    return Content(content_id=uuid.uuid4(), content_type=kind, body={"title": title, "text": text},
                   citations=[f"{P}{n}" for n in slides])


SUMMARY = f"""## Overview
Transport protocols, subnets and wireless signals [{P}1, {P}2, {P}3].

## Moving data
- Each transport protocol uses port numbers [{P}2].
- UDP gives no guarantee [{P}2].

## IP Addressing and Subnets
- A /24 block has 254 usable addresses [{P}3].

## Key takeaways
- Choose a transport protocol that fits. Multipath propagation causes interference [{P}2, {P}4]."""


# ---------- finding the section ----------

@pytest.mark.parametrize("wanted, section, number, slides", [
    (concept("IP addressing", 3), "IP Addressing and Subnets", 3, [3]),          # named in the heading
    (concept("IP addressing", 9), "IP Addressing and Subnets", 3, [3]),          # also when the slides differ
    (concept("Transport protocols", 2), "Moving data", 2, [2]),                  # a specific section before the overview
    (concept("Multipath propagation", 4), "Key takeaways", 4, [2, 4]),           # a general section if nothing else has it
])
def test_the_matching_section_is_found(wanted, section, number, slides):
    link = best_section(wanted, content(SUMMARY))
    assert (link["section"], link["section_number"], link["slides"]) == (section, number, slides)


@pytest.mark.parametrize("wanted", [
    concept("Congestion control", 2),      # same slide, other subject
    concept("UDP checksum field", 2),      # same slide, only one word of three
    concept("Multipath propagation", 1),   # words are there, but it is about other slides
    concept("", 2),
])
def test_a_section_about_something_else_is_not_linked(wanted):
    assert best_section(wanted, content(SUMMARY)) is None


def test_an_explanation_links_as_a_whole_when_its_topic_is_the_concept():
    text = f"Intro.\n\n## First step\nCount bits [{P}3].\n\n## Example\nA /24 block [{P}3]."
    link = best_section(concept("Subnets", 7), content(text, "EXPLANATION", "What is a subnet?"))
    assert (link["section"], link["section_number"], link["title"]) == (None, None, "What is a subnet?")
    plain = content(f"Routers forward packets [{P}2].", "EXPLANATION", "How the internet works", slides=(2,))
    assert best_section(concept("Congestion control", 2), plain) is None
    assert best_section(concept("Routers", 2), plain)["section_number"] is None


def test_sections_of_a_text():
    assert sections("no headings") == [(None, "", "no headings")]
    assert [(n, h) for n, h, _ in sections("start\n# A\nx\n### B  \ny\n#tag")] == [(None, ""), (1, "A"), (2, "B")]
    assert sections("") == []


# ---------- through the API ----------

def test_the_result_links_each_weak_concept_to_published_text(quiz, db):  # noqa: F811
    db.get(Content, uuid.UUID(quiz.content_id)).body = {
        "title": "Networks", "text": "## Overview\nAll.\n\n## IP addressing\nA /24 block."}
    db.commit()
    attempt_id, result = take(quiz.student, db, quiz.quiz_id, right=False)
    names = {i["concept"] for i in result["items"]}
    assert {r["concept"] for r in result["revision"]} == names == {"IP addressing"}
    [advice] = result["revision"]
    [link] = advice["read_again"]
    assert link["content_id"] == quiz.content_id and advice["message"] is None
    assert (link["section"], link["section_number"], link["content_type"]) == ("IP addressing", 2, "SUMMARY")
    # the link opens for the student, and the same advice is in the list of concepts
    shown = quiz.student.get(f"{STUD}/lectures/{quiz.lecture_id}")["content"]
    assert link["content_id"] in [c["content_id"] for c in shown]
    [listed] = quiz.student.get(f"{STUD}/lectures/{quiz.lecture_id}/concepts")
    assert listed["read_again"] == advice["read_again"]
    quiz.other_student.get(f"{STUD}/attempts/{attempt_id}", 404)
    quiz.professor.get(f"{STUD}/attempts/{attempt_id}", 403)


def test_it_says_so_when_nothing_published_covers_the_concept(quiz, db):  # noqa: F811
    _, result = take(quiz.student, db, quiz.quiz_id, right=False)  # the fake summary does not name the concept
    [advice] = result["revision"]
    assert advice["read_again"] == [] and advice["message"] == NOT_COVERED


def test_only_published_content_is_linked(quiz, db):  # noqa: F811
    draft = quiz.professor.done(make_content(quiz.professor, quiz.lecture_id, "EXPLANATION",
                                             "IP addressing"))["content_id"]
    attempt_id, result = take(quiz.student, db, quiz.quiz_id, right=False)
    assert result["revision"][0]["read_again"] == [] and draft not in str(result)
    publish(quiz.professor, draft)
    path = f"{STUD}/attempts/{attempt_id}"
    assert [r["content_id"] for r in quiz.student.get(path)["revision"][0]["read_again"]] == [draft]
    quiz.professor.post(f"{PROF}/content/{draft}/reject")  # taken back: the old result stops linking to it
    assert quiz.student.get(path)["revision"][0]["message"] == NOT_COVERED


def test_a_dropped_student_gets_no_links(quiz, db):  # noqa: F811
    publish(quiz.professor, quiz.professor.done(make_content(
        quiz.professor, quiz.lecture_id, "EXPLANATION", "IP addressing"))["content_id"])
    attempt_id, result = take(quiz.student, db, quiz.quiz_id, right=False)
    assert result["revision"][0]["read_again"]
    db.scalar(select(Enrollment)).status = "DROPPED"
    db.commit()
    assert quiz.student.get(f"{STUD}/attempts/{attempt_id}")["revision"][0]["read_again"] == []


def test_no_advice_for_concepts_that_are_not_weak(quiz, db, fake_ai):  # noqa: F811
    fake_ai.calls.clear()
    _, result = take(quiz.student, db, quiz.quiz_id)
    assert result["revision"] == []
    [concept] = quiz.student.get(f"{STUD}/lectures/{quiz.lecture_id}/concepts")
    assert concept["weak"] is False and concept["read_again"] == [] and concept["message"] is None
    assert fake_ai.calls == []  # code only


# ---------- 50 MB ----------

def test_the_upload_limit_is_50_mb():
    assert Settings.model_fields["lecture_max_mb"].default == 50
    assert ingest.MAX_BYTES == 50 * 1024 * 1024
    with pytest.raises(ValidationError):
        Settings(lecture_max_mb=51)


def test_exactly_50_mb_is_accepted_and_one_byte_more_is_refused(campus, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "lecture_max_mb", 50)
    start, size = b"%PDF-1.7", 50 * 1024 * 1024
    error = upload(campus.professor, campus.lecture_id, start + b"0" * (size - len(start) + 1), code=413)
    assert "50 MB" in error["detail"]
    job = upload(campus.professor, campus.lecture_id, start + b"0" * (size - len(start)))
    assert "larger than" not in campus.professor.failed(job)  # the size is fine; it only is not a real PDF
