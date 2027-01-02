"""Dalil, the Tutor (update spec D4): the first visit, and the lecture page of the open book with its lit line.

The lit line is never written by the AI: it is a sentence of the lecture's own text, so it is really in the lecture.
It is the sentence closest in meaning to the answer, measured by the search service's multilingual model, so an
Arabic answer finds its English sentence (Maya, 2 January 2027). A sentence with a number the answer gives comes
first. If no sentence is close enough, the page is shown without a lit line ("From this page"). If the AI said the
lecture does not cover the question, there is no page at all ("not found")."""
import re
import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.education.lectures import Refused
from app.education import ai
from app.education.models import DalilSeen, Sender, TutorMessage, TutorSession

WORD = re.compile(r"\w+", re.UNICODE)
# how close in meaning (cosine of the bge-m3 embeddings) a sentence must be to a sentence of the answer to be lit
LIT_MIN_SIMILARITY = 0.70  # other sentences of the same page score about 0.60-0.67 (20-question check)
EXTRA_LABEL = re.compile(r"(?:\*\*)?\s*(?:additional teaching|شرح إضافي|تعليم إضافي)\s*:", re.IGNORECASE)
NUMBER_MARGIN = 0.10  # a sentence with the answer's number wins only this close to the best one; further away the
# answer only repeats an example number (question 16 of the hand check: "64 addresses" over the sentence it explains)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
BULLETS = ("•", "-", "–", "*", "·")
# a numbered heading such as "3. Optimizers and Batches": its own line, never joined to the line before
HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[A-Z]\.)\s+\S")
MATH = re.compile(r"\$\$[^$]*\$\$|\$[^$]*\$")
LATEX = re.compile(r"\\[A-Za-z]+|[{}^$_]")
# the slides write the letter itself ("η = 0.001"), so the common LaTeX names become it
SIGNS = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "eta": "η", "theta": "θ",
         "lambda": "λ", "mu": "μ", "sigma": "σ", "partial": "∂", "times": "×", "cdot": "·", "approx": "≈"}
SHOWN_CITATION = re.compile(r"\[\s*slides?\s*[\d,\s]+\]", re.I)  # "[slide 2]" as the student reads it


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
        if lines and lines[-1] in BULLETS:
            lines[-1] = f"{lines[-1]} {line}"
        elif (lines and len(lines[-1]) >= WRAPPED and not re.search(r"[.!?:;]$", lines[-1])
              and line not in BULLETS and not HEADING.match(line)):
            lines[-1] = f"{lines[-1]} {line}"
        else:
            lines.append(line)
    return "\n".join(lines)


def sentences(text: str) -> list[str]:
    """Whole sentences of a page, in the order of the page, each exactly as it is in tidy(text)."""
    found = []
    for line in tidy(text).split("\n"):
        line = line.lstrip("•-–*· ")
        for part in (p for piece in re.split(r"\s+[•·]\s+", line) for p in re.split(r"(?<=[.!?])\s+", piece)):
            part = part.strip()
            words = len(WORD.findall(part))
            # a heading, a table cell or a list fragment is not a sentence: it must end like one or be long
            if words >= 5 and (re.search(r"[.!?:]$", part) or words >= SENTENCE_WORDS) and part[0] not in "+|":
                found.append(part)
    return found


def _numbers(text: str) -> set[str]:
    """Numbers that say something: 938, 60,000 or 0.001 (not a lone 5 or 7: "7-layer" or "5 epochs" match too much)."""
    found = {n.replace(",", "") for n in NUMBER.findall(text)}
    return {n for n in found if len(n) > 1}


def answer_numbers(answer: str) -> set[str]:
    """The numbers the answer gives, in its words and in its formulas ("$\\eta = 0.001$"), not in its citations."""
    return _numbers(SHOWN_CITATION.sub(" ", ai.CITATION.sub(" ", answer or "")))


def _plain(formula: re.Match) -> str:
    """"$\\beta_1 = 0.9$" -> "β 1 = 0.9": the formula is kept for its meaning, without its LaTeX signs."""
    plain = LATEX.sub(lambda m: f" {SIGNS.get(m.group(0)[1:], '')} ", formula.group(0))
    return " " + " ".join(plain.split()) + " "


def answer_sentences(answer: str, formulas: bool = False) -> list[str]:
    """The sentences of the answer that state something from the lecture: no citations, no question to the student
    (the follow-up) and no "Additional teaching:" part. Formulas are left out, or kept as plain text (formulas=True)."""
    text = MATH.sub(_plain if formulas else " ", SHOWN_CITATION.sub(" ", ai.CITATION.sub(" ", answer or "")))
    # the label can also come in the middle of a paragraph (gemini, 2 January 2027): what follows it is not compared
    text = EXTRA_LABEL.split(text)[0]
    found = []
    for paragraph in text.split("\n"):
        for part in re.split(r"(?<=[.!?\u061f])\s+", paragraph):
            part = " ".join(part.split())
            if len(WORD.findall(part)) >= 3 and not part.endswith(("?", "\u061f")):
                found.append(part)
    return found


def lit_line(answer: str, pages: list[dict],
             similar: Callable[[list[str], list[str]], list[list[float]] | None] | None = None
             ) -> tuple[dict, str | None] | None:
    """The cited page and the one sentence of it closest in meaning to the answer. (page, None) when no sentence is
    close enough or the meaning cannot be measured; None when there is no page."""
    if not pages:
        return None
    said = answer_sentences(answer)
    # Formulas pull the worked examples ahead (hand check 1, 15, 18), so the meaning is measured without them; only
    # when nothing is close enough, with them as plain text: some answers say their facts only in formulas
    # ("the defaults are $\\eta = 0.001$, $\\beta_1 = 0.9$", Arabic test 11 and 12, 2 January 2027). One call for both.
    with_formulas = [s for s in answer_sentences(answer, formulas=True) if s not in said]
    candidates = [(page, sentence) for page in pages for sentence in sentences(page.get("text", ""))]
    if not (said or with_formulas) or not candidates:
        return pages[0], None
    scores = (similar or ai.similarity)(said + with_formulas, [sentence for _, sentence in candidates])
    if not scores:
        return pages[0], None
    for rows in (scores[:len(said)], scores):
        if not rows:
            continue
        best = [max(row[i] for row in rows) for i in range(len(candidates))]
        top = max(range(len(candidates)), key=best.__getitem__)
        close = [i for i in range(len(candidates)) if best[i] >= LIT_MIN_SIMILARITY]
        if close:
            break
    if not close:
        return candidates[top][0], None
    wanted = answer_numbers(answer)
    with_number = [i for i in close if wanted & _numbers(candidates[i][1]) and best[i] >= best[top] - NUMBER_MARGIN]
    pick = max(with_number or close, key=best.__getitem__)
    return candidates[pick]


def page_of(db: Session, session: TutorSession, message_id: uuid.UUID, document: dict) -> dict:
    """The right side of the open book for one answer of this chat."""
    message = db.get(TutorMessage, message_id)
    if message is None or message.session_id != session.session_id or message.sender != Sender.TUTOR.value:
        raise Refused("Unknown answer", 404)
    if message.covered == "no":
        return {"found": False, "page": None, "title": None, "text": None, "lit": None}
    wanted = set(ai.slides_of(message.citations))
    pages = [p for p in document["pages"] if p["page"] in wanted]
    # the meaning is measured only while the lit line is on (DALIL_LIT_LINE), so nothing is sent when it is off
    picked = lit_line(message.text, pages) if settings.dalil_lit_line else (pages[0], None) if pages else None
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
