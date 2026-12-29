"""Steps 12 and 15: model-based checkers C1-C6 and the metrics computed from their output.
Checkers always run with the checker/judge model (a different family from the generator)."""
from __future__ import annotations

import json
import random
import re

from . import prompts, schemas
from .checks import inline_citations, quote_in_slide
from .evidence import evidence_block, content
from .llm import estimate_tokens

LETTERS = "ABCD"


def _user(lecture_name: str, slides: list[dict], blocks: list[str], task: str) -> str:
    return "\n\n".join([evidence_block(lecture_name, slides)] + blocks + [task])


def _system() -> str:
    return prompts.get("checker_system")


SAFETY = 0.75  # estimate_tokens() reads about 15% low, and Groq counts the reserved output in its per-minute limit


def input_budget(llm) -> int | None:
    """Largest input (estimated tokens) every model behind `llm` accepts in one request, or None if unlimited."""
    budgets = []
    for spec in (getattr(m, "spec", None) for m in (getattr(llm, "primary", llm), getattr(llm, "backup", None))):
        if not spec:
            continue
        limit = spec.get("max_input_tokens", 10**9)
        if "tpm" in spec:
            limit = min(limit, spec["tpm"] - spec.get("max_output_tokens", 4096))
        budgets.append(limit)
    return int(min(budgets) * SAFETY) if budgets and min(budgets) < 10**8 else None


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p for p in (x.strip() for x in parts) if p]


def _check_parts(lecture_name: str, slides: list[dict], candidate: str, kind: str, budget: int) -> list[tuple[list[dict], str]]:
    """Split a long candidate into consecutive sentence groups, each sent with only the slides it cites
    (uncited sentences borrow the slides of their neighbours), so every request fits `budget`."""
    by_id = {s["source_id"]: s for s in slides}
    sentences = _sentences(candidate)
    cited = [[c for c in inline_citations(s) if c in by_id] for s in sentences]
    for i, ids in enumerate(cited):  # uncited sentence: use the nearest cited neighbour's slides
        if not ids:
            for j in sorted(range(len(cited)), key=lambda j: abs(j - i)):
                if cited[j]:
                    cited[i] = cited[j]
                    break
    overhead = estimate_tokens(_system(), prompts.get("C1"), f'<candidate type="{kind}"></candidate>') + 200

    def cost(group: list[int]) -> int:
        ids = {c for i in group for c in cited[i]}
        return overhead + estimate_tokens(evidence_block(lecture_name, [by_id[c] for c in ids]),
                                          *(sentences[i] for i in group))

    groups, current = [], []
    for i in range(len(sentences)):
        if current and cost(current + [i]) > budget:
            groups.append(current)
            current = []
        current.append(i)
    if current:
        groups.append(current)
    parts = []
    for group in groups:
        ids = list(dict.fromkeys(c for i in group for c in cited[i]))
        parts.append(([by_id[c] for c in ids] or slides[:1], " ".join(sentences[i] for i in group)))
    return parts


def _display_text(text):
    from .text import squash
    text = text.replace("’", "'").replace("‘", "'").replace(r"\%", "%")
    text = re.sub(r"(?<=\w)[ \t]+'s\b", "'s", text)
    text = re.sub(r"\$([A-Za-z](?:,[A-Za-z])+)\$", r"\1", text)
    text = re.sub(r"\$([A-Za-z])\\to\s+([A-Za-z])\$", r"\1→\2", text)
    text = re.sub(r"(?<!\w)\*\*([^*\n]+)\*\*(?!\w)", r"\1", text)
    text = re.sub(r"(?<![\w$])\$([A-Za-z])\$(?![\w$])", r"\1", text)
    return squash(text)


def _bullet_quote(quote, slide):
    # Only allow punctuation substitutions exactly where the PDF starts a bullet.
    text = re.sub(r"(?m)^[ \t]*[•●\uf071\uf0a7\uf034\uf038][ \t]*", "\x01", slide.get("text") or "")
    lines = [_display_text(t) for t in text.split("\x01") if t.strip()]
    if not lines:
        return False
    if "•" in quote:
        # An ordered list of complete bullet headings on this same page.
        headings = [_display_text(part) for part in quote.split("•")]
        if len(headings) >= 2 and all(len(part) >= 8 for part in headings):
            remaining = iter(line.split("\n")[0] for line in
                             (_display_text(t.splitlines()[0]) for t in text.split("\x01") if t.strip()))
            if all(part in remaining for part in headings):
                return True
    fragments = re.split(r"\s*(?:\.\.\.(?!,)|…)\s*", _display_text(quote))
    if any(len(f) < 8 for f in fragments):
        return False
    source = "\x01".join(lines)
    pos = 0
    for f in fragments:
        # Match contiguous text, with ordered gaps only for explicit ellipses.
        pattern = r"(?: |" + "\x01" + r")"
        pieces = re.split(r"([.,:;]? )", f)
        expr = "".join((re.escape(s) if i % 2 == 0 else
                        pattern if s == " " else "(?:" + re.escape(s[0]) + pattern + "|\x01)")
                       for i, s in enumerate(pieces))
        found = re.search(expr, source[pos:])
        if not found:
            return False
        pos += found.end()
    return True


def _invalid_claim(c, by_id, *, display=False):
    ids = c["supporting_ids"]
    if not c["claim"].strip() or (set(ids) | set(c["cited_ids"])) - by_id.keys():
        return True
    if c["label"] in ("additional_teaching", "scope_statement", "not_supported") and not c["quote"] and not ids:
        return False
    return (not ids or c["evidence_type"] == "none" or not c["quote"].strip()
            or not any(quote_in_slide(c["quote"], by_id[s], include_visual=True)
                       or (display and _bullet_quote(c["quote"], by_id[s])) for s in ids))


def _claims_once(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str,
                 max_output_tokens: int | None = None) -> dict:
    by_id = {s["source_id"]: s for s in slides}
    block = f'<candidate type="{kind}">{content(candidate)}</candidate>'
    result, retried = None, False
    for attempt in range(2):
        task = prompts.get("C1") + ("\nCopy every quote exactly, word for word, from the slide." if attempt else "")
        response = llm.generate(_system(), _user(lecture_name, slides, [block], task), schema=schemas.C1, task="C1",
                                max_output_tokens=max_output_tokens)
        if not response.ok:
            return {"ok": False, "error": response.error}
        bad = [c for c in response.parsed["claims"]
               if _invalid_claim(c, by_id)]
        result = response.parsed
        if not bad:
            break
        retried = True
    return {"ok": True, "claims": result["claims"], "retried": retried, "model": response.model}


def _claims_piece(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str, depth: int = 0) -> dict:
    """One piece; if the checker's reply is cut off (its hidden reasoning sometimes runs long),
    check the two halves separately, or retry a single sentence once."""
    part = _claims_once(llm, lecture_name, slides, candidate, kind)
    if part["ok"] or not str(part.get("error", "")).startswith("Incomplete output") or depth >= 2:
        return part
    # First try the whole piece again with more room: a reasoning judge (Nemotron) can spend its whole output budget
    # thinking about maths, and checking halves separately loses context (calculus q06, 2026-12-03). Only for a model
    # that allows more than its normal output size; otherwise the same request would just fail again.
    spec = getattr(llm, "spec", None) or {}
    if depth == 0 and spec.get("max_output_tokens_limit", 0) > spec.get("max_output_tokens", 4096):
        bigger = _claims_once(llm, lecture_name, slides, candidate, kind, max_output_tokens=spec["max_output_tokens_limit"])
        if bigger["ok"] or not str(bigger.get("error", "")).startswith("Incomplete output"):
            return {**bigger, "retried": True} if bigger["ok"] else bigger
    sentences = _sentences(candidate)
    if len(sentences) < 2:
        return _claims_once(llm, lecture_name, slides, candidate, kind)
    half = len(sentences) // 2
    merged = {"ok": True, "claims": [], "retried": True, "model": None}
    for text in (" ".join(sentences[:half]), " ".join(sentences[half:])):
        piece = _claims_piece(llm, lecture_name, slides, text, kind, depth + 1)
        if not piece["ok"]:
            return piece
        merged["claims"] += piece["claims"]
        merged["model"] = piece["model"]
    return merged


# ---------- C1: claims -> faithfulness ----------
def claim_check(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str) -> dict:
    by_id = {s["source_id"]: s for s in slides}
    budget = input_budget(llm)
    whole = estimate_tokens(_system(), _user(lecture_name, slides,
                                             [f'<candidate type="{kind}">{content(candidate)}</candidate>'], prompts.get("C1")))
    if budget is None or whole <= budget:
        parts = [(slides, candidate)]
    else:  # too large for the checker's per-request limit: check it in pieces
        parts = _check_parts(lecture_name, slides, candidate, kind, budget)
    claims, retried, model = [], False, None
    for part_slides, part_text in parts:
        part = _claims_piece(llm, lecture_name, part_slides, part_text, kind)
        if not part["ok"]:
            return {"ok": False, "error": part["error"]}
        claims += part["claims"]
        retried = retried or part["retried"]
        model = part["model"]
    unverified = [c for c in claims if _invalid_claim(c, by_id, display=True)]
    if kind == "summary" and unverified and any(
        (set(c["cited_ids"]) | set(c["supporting_ids"])) - by_id.keys() for c in unverified
    ):
        # Never silently drop an invented citation. Re-evaluate only unresolved claims.
        targets = [c["claim"] for c in unverified]
        instruction = prompts.get("C1") + (
            "\nRecheck only these claims. Copy each claim exactly, in this order. "
            "Use only supplied slide IDs. cited_ids must appear in the candidate. "
            "Quote one short contiguous passage exactly.\n" + json.dumps(targets, ensure_ascii=False))
        block = f'<candidate type="{kind}">{content(candidate)}</candidate>'
        reply = llm.generate(_system(), _user(lecture_name, slides, [block], instruction),
                             schema=schemas.C1, task="C1")
        revised = reply.parsed["claims"] if reply.ok else []
        if ([c["claim"] for c in revised] == targets and
                all(not _invalid_claim(c, by_id, display=True) and
                    set(c["cited_ids"]) <= set(inline_citations(candidate)) for c in revised)):
            replacements = iter(revised)
            claims = [next(replacements) if c in unverified else c for c in claims]
            unverified = []
            retried = True
    if unverified or not claims:
        return dict(ok=False, error="C1 unresolved evidence", claims=claims,
                    unverified_quotes=len(unverified), faithfulness=None, citation_accuracy=None)
    # extra teaching and "the lecture does not cover X" statements cannot be quoted from a slide: reported, not scored
    counted = [c for c in claims if c["label"] not in ("additional_teaching", "scope_statement") and c not in unverified]
    count = {label: sum(c["label"] == label for c in counted)
             for label in ("supported", "partially_supported", "not_supported", "contradicted")}
    denominator = sum(count.values())
    cited = [c for c in counted if c["cited_ids"]]
    return {"ok": True, "model": model, "claims": claims, "counts": count, "retried": retried, "parts": len(parts),
            "n_claims": len(claims), "additional_teaching": sum(c["label"] == "additional_teaching" for c in claims),
            "scope_statements": sum(c["label"] == "scope_statement" for c in claims),
            "unverified_quotes": len(unverified),
            "faithfulness": count["supported"] / denominator if denominator else None,
            "contradiction_rate": count["contradicted"] / denominator if denominator else None,
            "citation_accuracy": (sum(bool(set(c["cited_ids"]) & set(c["supporting_ids"])) for c in cited) / len(cited)
                                  if cited else None)}


def claim_findings(check: dict) -> list[dict]:
    findings = []
    for i, c in enumerate(check.get("claims", []), 1):
        wrong_citation = c["label"] == "supported" and c["cited_ids"] and not set(c["cited_ids"]) & set(c["supporting_ids"])
        if c["label"] in ("contradicted", "not_supported", "partially_supported") or wrong_citation:
            findings.append({"id": f"f{i}", "issue": "wrong citation" if wrong_citation else c["label"],
                             "details": f"Claim: {c['claim']} | Reason: {c['reason']}",
                             "slide_ids": c["supporting_ids"] or c["cited_ids"]})
    return findings


def claims_unscored(check: dict) -> bool:
    """The check ran but no claim could be counted (all extra teaching, or no quote found on its slide):
    there is nothing to score, so the output must not count as verified."""
    return bool(check.get("ok")) and check.get("faithfulness") is None


def claims_flagged(check: dict, threshold: float) -> bool:
    if not check.get("ok"):
        return False
    return check["counts"]["contradicted"] > 0 or (check["faithfulness"] is not None and check["faithfulness"] < threshold)


# ---------- C2: key-point coverage ----------
def coverage_check(llm, lecture_name: str, slides: list[dict], key_points: list[dict], candidate: str, kind: str, *, _retry=False) -> dict:
    expected = [p["id"] for p in key_points]
    if not expected or len(set(expected)) != len(expected) or any(not k.strip() for k in expected):
        raise ValueError("Missing or duplicate gold points")
    blocks = ["<key_points>\n" + json.dumps([{k: p[k] for k in ("id", "point", "slide_ids")} for p in key_points],
                                            ensure_ascii=False) + "\n</key_points>",
              f'<candidate type="{kind}">{content(candidate)}</candidate>']
    instruction = prompts.get("C2")
    if _retry:
        instruction += ("\nRecheck only the listed IDs. For each non-missing point copy one short, "
                        "uninterrupted exact substring of the candidate supporting your decision. "
                        "Prefer a distinctive prose clause. Do not paraphrase, render formulas or join fragments.")
    response = llm.generate(_system(), _user(lecture_name, slides, blocks, instruction), schema=schemas.C2, task="C2")
    if _retry and not response.ok and response.error == "Incomplete output (finish reason: error)":
        # Only a confirmed provider error, never retry an unknown dispatch or a scored response.
        response = llm.generate(_system(), _user(lecture_name, slides, blocks, instruction + "\nReturn the complete JSON object."),
                                schema=schemas.C2, task="C2")
    if not response.ok:
        return {"ok": False, "error": response.error}
    from .text import squash
    points = response.parsed["points"]
    invalid = set(expected) if sorted(p["id"] for p in points) != sorted(expected) else set()
    for p in points:
        quote = squash(p["candidate_quote"])
        if p["label"] != "missing" and (not quote or quote not in squash(candidate)):
            rendered = _display_text(p["candidate_quote"])
            if not rendered or rendered not in _display_text(candidate):
                invalid.add(p["id"])
    if invalid and not _retry:
        retry = coverage_check(llm, lecture_name, slides, [p for p in key_points if p["id"] in invalid],
                               candidate, kind, _retry=True)
        if retry["ok"]:
            merged = {p["id"]: p for p in points if p["id"] not in invalid}
            merged.update({p["id"]: p for p in retry["points"]})
            points = [merged[k] for k in expected]
            invalid.clear()
    if invalid:
        return dict(ok=False, coverage=None, points=points, error="C2 invalid IDs or candidate spans")
    labels = [p["label"] for p in points]
    total = len(key_points)
    return {"ok": True, "points": points,
            "coverage": (labels.count("covered") + 0.5 * labels.count("partial")) / total if total else None,
            "incorrect_rate": labels.count("incorrect") / total if total else None}


# ---------- C3: blind solver ----------
def blind_solve(llm, lecture_name: str, slides: list[dict], question: dict, seed: int = 0) -> dict:
    order = list(range(4))
    random.Random(seed).shuffle(order)
    item = {"stem": question["stem"], "options": {LETTERS[i]: question["options"][j] for i, j in enumerate(order)}}
    block = "<quiz_item>\n" + json.dumps(item, ensure_ascii=False) + "\n</quiz_item>"
    response = llm.generate(_system(), _user(lecture_name, slides, [block], prompts.get("C3")), schema=schemas.C3, task="C3")
    if not response.ok:
        return {"ok": False, "error": response.error, "model": response.model}
    out = response.parsed
    to_original = lambda letter: None if letter == "none" else order[LETTERS.index(letter)]
    best = to_original(out["best_option"])
    if out["verdict"] == "single_answer":
        letter = out["best_option"]
        consistent = (letter in LETTERS and out["defensible_options"] == [letter]
                      and all(out["option_judgments"][k]["judgment"] ==
                              ("correct" if k == letter else "incorrect") for k in LETTERS))
        support = set(out["supporting_ids"])
        if not support <= {s["source_id"] for s in slides} or not any(
                s["source_id"] in support and quote_in_slide(out["quote"], s, True) for s in slides):
            return dict(ok=False, model=response.model, raw=out, error="Missing C3 evidence")
        if not consistent:
            return dict(ok=False, model=response.model, raw=out, error="Contradictory C3 judgment")
    return {"ok": True, "model": response.model, "order": order, "raw": out, "verdict": out["verdict"],
            "best_index": best, "defensible_indices": sorted(to_original(x) for x in out["defensible_options"]),
            "key_confirmed": out["verdict"] == "single_answer" and best == question["answer_index"]}


# ---------- C4: item review ----------
def review_item(llm, lecture_name: str, slides: list[dict], question: dict) -> dict:
    item = {"stem": question["stem"], "options": {LETTERS[i]: o for i, o in enumerate(question["options"])},
            "key": LETTERS[question["answer_index"]], "explanation": question["explanation"],
            "distractor_rationales": question["distractor_rationales"], "bloom_level": question["bloom_level"],
            "citations": question["citations"]}
    block = "<quiz_item>\n" + json.dumps(item, ensure_ascii=False) + "\n</quiz_item>"
    response = llm.generate(_system(), _user(lecture_name, slides, [block], prompts.get("C4")), schema=schemas.C4, task="C4")
    if not response.ok:
        return {"ok": False, "error": response.error}
    return validate_review(question, response.parsed, response.model)


def validate_review(question, result, model):
    expected = sorted(set(LETTERS) - {LETTERS[question["answer_index"]]})
    distractors = result["distractor_quality"]
    if sorted(d["option"] for d in distractors) != expected or (
            result["verdict"] == "pass" and (
                not result["answerable_from_cited"] or not result["explanation_correct"]["value"]
                or any(d["label"] == "also_correct" for d in distractors))):
        return dict(ok=False, error="Inconsistent C4 review", raw=result, model=model)
    return {"ok": True, "model": model, **result}


def quiz_item_valid(solves: list[dict], review: dict) -> bool:
    return (len(solves) == 2 and all(s.get("ok") and s.get("key_confirmed") for s in solves)
            and all(s.get("model") for s in solves) and solves[0]["model"] != solves[1]["model"]
            and review.get("ok") and review["verdict"] == "pass")


# ---------- C5: tutor mode ----------
def mode_check(llm, lecture_name: str, slides: list[dict], history: str, turn: dict) -> dict:
    block = (f"<conversation_history>{history or '(none)'}</conversation_history>\n"
             f'<turn mode="{turn["mode"]}" covered_by_lecture="{turn.get("covered_by_lecture", "")}">\n'
             f"<student_request>{turn['message']}</student_request>\n<tutor_reply>{turn['answer']}</tutor_reply>\n</turn>")
    response = llm.generate(_system(), _user(lecture_name, slides, [block], prompts.get("C5")), schema=schemas.C5, task="C5")
    if not response.ok:
        return {"ok": False, "error": response.error}
    checks = response.parsed["checks"]
    applicable = [c for c in checks.values() if c["value"] != "not_applicable"]
    return {"ok": True, "checks": checks,
            "compliance": sum(c["value"] == "true" for c in applicable) / len(applicable) if applicable else None}


# ---------- C6: key-point builder (draft for human review) ----------
def build_key_points(llm, lecture_name: str, slides: list[dict], question: str | None = None) -> dict:
    task = prompts.render(prompts.get("C6"), question=question or "")
    response = llm.generate(_system(), _user(lecture_name, slides, [], task), schema=schemas.C6, task="C6")
    if not response.ok:
        return {"ok": False, "error": response.error}
    allowed = {s["source_id"] for s in slides}
    points = [p for p in response.parsed["key_points"] if set(p["slide_ids"]) <= allowed and p["slide_ids"]]
    return {"ok": True, "key_points": points, "status": "draft - needs human review"}
