"""Dalil, the Tutor (update spec D4): the first visit, and the lecture page of the open book with its lit line.

The lit line is never written by the AI: it is a sentence of the lecture's own text, found by code, so it is really
in the lecture. If no sentence matches well enough, the page is shown without a lit line ("From this page"). If the
AI said the lecture does not cover the question, there is no page at all ("not found")."""
import re
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.education.lectures import Refused
from app.education import ai
from app.education.models import DalilSeen, Sender, TutorMessage, TutorSession

WORD = re.compile(r"\w+", re.UNICODE)
# small words that say nothing about the content
COMMON = set("""a an the and or but if of to in on at by for from with without into onto over under than then
this that these those it its is are was were be been being has have had do does did not no can could will would
should may might must so such as also very more most less least each every any all some other another which who
whom whose what when where why how there here their them they we you your our us i he she his her one two many much
only just like about between because while during after before same own both either neither""".split())
# a sentence needs this many of its content words in the answer, and this share of them, to be lit
LIT_MIN_WORDS = 3
LIT_MIN_SHARE = 0.5


def _content(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text) if len(w) > 2 and w.lower() not in COMMON and not w.isdigit()}


SENTENCE_WORDS = 10  # a part with no end mark counts as a sentence only from this many words
WRAPPED = 60  # a line at least this long that does not end a sentence was wrapped by the PDF: join it to the next


def tidy(text: str) -> str:
    """The page text with the PDF's wrapped lines joined again, so a sentence is never cut in two. Short lines
    (headings, table cells) stay on their own line. A bullet on its own line goes in front of the next line."""
    lines: list[str] = []
    for raw in (text or "").replace("\r", "").split("\n"):
        line = " ".join(raw.split())
        if not line:
            continue
        if lines and lines[-1] in ("•", "-", "–", "*", "·"):
            lines[-1] = f"{lines[-1]} {line}"
        elif lines and len(lines[-1]) >= WRAPPED and not re.search(r"[.!?:;]$", lines[-1]):
            lines[-1] = f"{lines[-1]} {line}"
        else:
            lines.append(line)
    return "\n".join(lines)


def sentences(text: str) -> list[str]:
    """Whole sentences of a page, in the order of the page, each exactly as it is in tidy(text)."""
    found = []
    for line in tidy(text).split("\n"):
        line = line.lstrip("•-–*· ")
        for part in re.split(r"(?<=[.!?])\s+", line):
            part = part.strip()
            words = len(WORD.findall(part))
            # a heading, a table cell or a list fragment is not a sentence: it must end like one or be long
            if words >= 5 and (re.search(r"[.!?:]$", part) or words >= SENTENCE_WORDS) and part[0] not in "+|":
                found.append(part)
    return found


def lit_line(answer: str, pages: list[dict]) -> tuple[dict, str | None] | None:
    """The cited page and the one sentence of it that the answer says most clearly. (page, None) when no sentence is
    close enough; None when there is no page."""
    if not pages:
        return None
    said = _content(ai.CITATION.sub(" ", answer or ""))
    best, best_page, best_score = None, pages[0], (0, 0.0)
    for page in pages:
        for sentence in sentences(page.get("text", "")):
            words = _content(sentence)
            if not words:
                continue
            shared = len(words & said)
            share = shared / len(words)
            score = (shared, share)  # the sentence that says most of the answer first, then the closest one
            if shared >= LIT_MIN_WORDS and share >= LIT_MIN_SHARE and score > best_score:
                best, best_page, best_score = sentence, page, score
    return best_page, best


def page_of(db: Session, session: TutorSession, message_id: uuid.UUID, document: dict) -> dict:
    """The right side of the open book for one answer of this chat."""
    message = db.get(TutorMessage, message_id)
    if message is None or message.session_id != session.session_id or message.sender != Sender.TUTOR.value:
        raise Refused("Unknown answer", 404)
    if message.covered == "no":
        return {"found": False, "page": None, "title": None, "text": None, "lit": None}
    wanted = set(ai.slides_of(message.citations))
    pages = [p for p in document["pages"] if p["page"] in wanted]
    picked = lit_line(message.text, pages)
    if picked is None:  # an answer with no cited page
        return {"found": True, "page": None, "title": None, "text": None, "lit": None}
    page, sentence = picked
    return {"found": True, "page": page["page"], "title": page.get("title") or None,
            "text": tidy(page.get("text", "")),
            "lit": sentence if settings.dalil_lit_line else None}


def state(db: Session, student_id: uuid.UUID) -> dict:
    seen = db.scalar(select(DalilSeen.seen_at).where(DalilSeen.student_id == student_id))
    return {"seen": seen is not None, "levels": settings.dalil_levels, "lit_line": settings.dalil_lit_line}


def mark_seen(db: Session, student_id: uuid.UUID) -> None:
    db.execute(insert(DalilSeen).values(student_id=student_id).on_conflict_do_nothing())
    db.commit()
