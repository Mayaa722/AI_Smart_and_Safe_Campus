"""Step 8: rewrite follow-ups into standalone questions and split multi-question messages.
Used for search only; the generator always receives the student's original message."""
from __future__ import annotations

import json
import re

from . import prompts, schemas
from .evidence import attr
from .text import document_language, language_of, word_count

# "why" is not a reference word: "Why is cosh^2 x - sinh^2 x = 1?" is complete, and rewriting it lost the formula (2026-11-29)
REFERENCE_START = re.compile(r"^\s*(it|this|that|these|those|they|them|and|also|what about|how about)\b", re.I)


def needs_rewrite(message: str, history: list[dict], quiz_context: dict | None,
                  lecture_language: str = "English") -> bool:
    """A question in another language than the lecture always goes through the query step, which writes the search
    query in the lecture's language (Maya, 2 January 2027). The Arabic question mark counts like "?"."""
    marks = message.count("?") + message.count("\u061f")
    return bool(history or quiz_context or marks > 1 or REFERENCE_START.search(message)
                or language_of(message) != lecture_language)


def format_history(history: list[dict], turns: int = 6, reply_chars: int = 300) -> str:
    """Last `turns` exchanges verbatim (replies trimmed); older ones reduced to the student's topics."""
    recent, older = history[-2 * turns:], history[:-2 * turns]
    lines = []
    if older:
        topics = [m["content"][:100] for m in older if m["role"] == "student"]
        lines.append("Earlier topics (summary): " + " | ".join(topics))
    for message in recent:
        text = message["content"] if message["role"] == "student" else message["content"][:reply_chars]
        mode = f" ({message['mode']})" if message.get("mode") else ""
        lines.append(f"{message['role'].upper()}{mode}: {text}")
    return "\n".join(lines)


def prepare_queries(llm, document: dict, message: str, history: list[dict],
                    quiz_context: dict | None = None, language: str | None = None, force: bool = False) -> dict:
    """force=True rewrites even a standalone question (used when the evidence gate is unsure)."""
    fallback = {"needs_lecture": True, "questions": [{"standalone_question": message, "search_query": message,
                                                      "is_followup": False, "resolved": True}],
                "used_model": False}
    language = language or document_language(document)
    if not force and not needs_rewrite(message, history, quiz_context, language):
        return fallback
    sections = list(dict.fromkeys(p.get("section", "") for p in document["pages"] if p.get("section")))
    user = (f'<lecture name="{attr(document["name"])}" language="{attr(language)}">\n'
            f"<section_titles>{json.dumps(sections[:40], ensure_ascii=False)}</section_titles>\n</lecture>\n"
            + (f"<quiz_context>{json.dumps(quiz_context, ensure_ascii=False)}</quiz_context>\n" if quiz_context else "")
            + f"<conversation_history>{format_history(history) or '(none)'}</conversation_history>\n"
            f"<student_message>{message}</student_message>\n\n" + prompts.get("query_task"))
    try:
        response = llm.generate(prompts.get("query_system"), user, schema=schemas.QUERY, task="query")
    except Exception as exc:  # never block the student on this step
        return {**fallback, "error": type(exc).__name__}
    if not response.ok:
        return {**fallback, "error": response.error}
    out = response.parsed
    # A rewritten question always needs the search; "no lecture needed" is only for messages with no question
    # ("thanks", "ok"). The model once set it to false for a follow-up whose answer it thought was in the chat
    # (big data q18), so the tutor got no slides and wrongly said "not covered" (2026-11-30).
    out["needs_lecture"] = bool(out["needs_lecture"] or out["questions"])
    limit = 3 * word_count(message) + 40
    # A question in another language than the lecture: the model sometimes gives only the lecture's term ("dropout"
    # for an Egyptian Arabic question, 2 January 2027). That term searches far better than the untranslated
    # question, so one or two words are allowed here; in the lecture's own language the 3-20 words stay.
    shortest = 1 if language_of(message) != language else 3
    valid = (len(out["questions"]) <= 4 and (out["questions"] or not out["needs_lecture"])
             and all(shortest <= word_count(q["search_query"]) <= 20 and word_count(q["standalone_question"]) <= limit
                     for q in out["questions"]))
    if not valid:
        return {**fallback, "error": "rewrite failed code checks"}
    return {**out, "used_model": True}
