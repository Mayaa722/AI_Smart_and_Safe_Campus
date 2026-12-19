"""Steps 12 and 15: model-based checkers C1-C6 and the metrics computed from their output.
Checkers always run with the checker/judge model (a different family from the generator)."""
from __future__ import annotations

import json
import random
import re

from . import prompts, schemas
from .checks import inline_citations, quote_in_slide
from .evidence import evidence_block
from .llm import estimate_tokens

LETTERS = "ABCD"


def _user(lecture_name: str, slides: list[dict], blocks: list[str], task: str) -> str:
    return "\n\n".join([evidence_block(lecture_name, slides)] + blocks + [task])


def _system() -> str:
    return prompts.get("checker_system")


SAFETY = 0.75  # estimate_tokens() reads about 15% low, and Groq counts the reserved output in its per-minute limit


MAX_SENTENCES = 12  # per request, so the checker never has to judge a very long list at once


def _specs(llm) -> list[dict]:
    models = (getattr(llm, "primary", llm), getattr(llm, "backup", None))
    return [m.spec for m in models if getattr(m, "spec", None)]


def reply_room(llm, sentences: int) -> int | None:
    """Output tokens to reserve for a claim check, or None for the model's normal size. Where a per-minute limit counts
    the reserved output (Groq), reserving only what this many sentences need leaves more room for slides and sentences.
    One sentence used 220-560 tokens, hidden reasoning included (2026-12-18). A cut-off reply is checked in halves."""
    for spec in _specs(llm):
        normal = spec.get("max_output_tokens", 4096)
        if "tpm" in spec and spec["tpm"] - normal < spec.get("max_input_tokens", 100_000):
            return min(normal, 1200 + 250 * sentences)
    return None


def input_budget(llm, room: int | None = None) -> int | None:
    """Largest input (estimated tokens) every model behind `llm` accepts in one request, or None if unlimited."""
    budgets = []
    for spec in _specs(llm):
        limit = spec.get("max_input_tokens", 10**9)
        if "tpm" in spec:
            limit = min(limit, spec["tpm"] - (room or spec.get("max_output_tokens", 4096)))
        budgets.append(limit)
    return int(min(budgets) * SAFETY) if budgets and min(budgets) < 10**8 else None


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p for p in (x.strip() for x in parts) if p]


def _units(candidate: str) -> list[str]:
    """Sentences, with a heading kept in front of the sentence it introduces (a heading alone holds no claim)."""
    units, heading = [], ""
    for sentence in _sentences(candidate):
        if re.match(r"#{1,6}\s", sentence):
            heading += sentence + "\n"
        else:
            units.append(heading + sentence)
            heading = ""
    return units + ([heading.strip()] if heading else [])


def _check_parts(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str) -> list[tuple[list[dict], str]]:
    """Split a long candidate into groups of sentences, each sent with every slide its sentences cite (uncited
    sentences borrow the slides of their neighbours), so every request fits. Sentences about the same slides go into
    the same request, so a slide is not sent again for each of them. Their order in the text is kept."""
    by_id = {s["source_id"]: s for s in slides}
    sentences = _units(candidate)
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

    def fits(group: list[int]) -> bool:
        return len(group) <= MAX_SENTENCES and cost(group) <= input_budget(llm, reply_room(llm, len(group)))

    groups: list[list[int]] = []
    # sentences that cite the most slides first: the others then join a request that already holds their slide
    for i in sorted(range(len(sentences)), key=lambda i: (-len(set(cited[i])), i)):
        open_groups = [g for g in groups if fits(g + [i])]
        if open_groups:  # the one that grows least
            min(open_groups, key=lambda g: cost(g + [i]) - cost(g)).append(i)
        else:
            groups.append([i])
    parts = []
    for group in sorted(sorted(g) for g in groups):
        ids = list(dict.fromkeys(c for i in group for c in cited[i]))
        parts.append(([by_id[c] for c in ids] or slides[:1], "\n".join(sentences[i] for i in group)))
    return parts


def _unquoted(claims: list[dict], by_id: dict) -> list[dict]:
    """Claims whose quote is not on any slide they name."""
    return [c for c in claims if c["supporting_ids"] and c["quote"]
            and not any(quote_in_slide(c["quote"], by_id[s], include_visual=True) for s in c["supporting_ids"] if s in by_id)]


def _unit_of(claim: dict, units: list[str]) -> int:
    """The sentence a claim was taken from: the one sharing the most words with it."""
    words = lambda text: set(re.findall(r"\w+", re.sub(r"\[[^\]]*:p\d+[^\]]*\]", " ", text).lower()))
    wanted = words(claim["claim"])
    return max(range(len(units)), key=lambda i: len(wanted & words(units[i])) / (len(words(units[i])) or 1) ** 0.5)


def _claims_once(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str,
                 max_output_tokens: int | None = None) -> dict:
    """One request, and one more when a quote is not word for word on its slide. The second request repeats only the
    sentences with such a quote: repeating a whole group lost quotes that were right the first time (2026-12-18)."""
    by_id = {s["source_id"]: s for s in slides}

    def ask(text: str, note: str = ""):
        return llm.generate(_system(), _user(lecture_name, slides, [f'<candidate type="{kind}">{text}</candidate>'],
                                             prompts.get("C1") + note), schema=schemas.C1, task="C1",
                            max_output_tokens=max_output_tokens)

    response = ask(candidate)
    if not response.ok:
        return {"ok": False, "error": response.error}
    claims = response.parsed["claims"]
    bad = _unquoted(claims, by_id)
    if bad:
        units = _units(candidate)
        again = {_unit_of(c, units) for c in bad}
        response = ask("\n".join(units[i] for i in sorted(again)) if len(again) < len(units) else candidate,
                       "\nCopy every quote exactly, word for word, from the slide.")
        if not response.ok:
            return {"ok": False, "error": response.error}
        claims = [c for c in claims if c not in bad and _unit_of(c, units) not in again] + response.parsed["claims"]
    return {"ok": True, "claims": claims, "retried": bool(bad), "model": response.model}


def _claims_piece(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str, depth: int = 0) -> dict:
    """One piece; if the checker's reply is cut off (its hidden reasoning sometimes runs long),
    check the two halves separately, or retry a single sentence once."""
    part = _claims_once(llm, lecture_name, slides, candidate, kind, reply_room(llm, len(_units(candidate))))
    if str(part.get("error", "")).startswith("Input too large") and len(slides) > 1:
        # one sentence that cites several full slides cannot be split further: send their text without the image
        # descriptions, and reserve less room for the reply. A claim taken from an image then counts as not supported.
        text_only = [{k: v for k, v in s.items() if k != "description"} for s in slides]
        part = _claims_once(llm, lecture_name, text_only, candidate, kind, max_output_tokens=2048)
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
    sentences = _units(candidate)
    if len(sentences) < 2:
        return _claims_once(llm, lecture_name, slides, candidate, kind)
    half = len(sentences) // 2
    merged = {"ok": True, "claims": [], "retried": True, "model": None}
    for text in ("\n".join(sentences[:half]), "\n".join(sentences[half:])):
        piece = _claims_piece(llm, lecture_name, slides, text, kind, depth + 1)
        if not piece["ok"]:
            return piece
        merged["claims"] += piece["claims"]
        merged["model"] = piece["model"]
    return merged


# ---------- C1: claims -> faithfulness ----------
def claim_check(llm, lecture_name: str, slides: list[dict], candidate: str, kind: str) -> dict:
    by_id = {s["source_id"]: s for s in slides}
    budget = input_budget(llm, reply_room(llm, len(_units(candidate))))
    whole = estimate_tokens(_system(), _user(lecture_name, slides,
                                             [f'<candidate type="{kind}">{candidate}</candidate>'], prompts.get("C1")))
    if budget is None or whole <= budget:
        parts = [(slides, candidate)]
    else:  # too large for the checker's per-request limit: check it in pieces
        parts = _check_parts(llm, lecture_name, slides, candidate, kind)
    claims, retried, model = [], False, None
    for part_slides, part_text in parts:
        part = _claims_piece(llm, lecture_name, part_slides, part_text, kind)
        if not part["ok"]:
            return {"ok": False, "error": part["error"]}
        claims += part["claims"]
        retried = retried or part["retried"]
        model = part["model"]
    unverified = _unquoted(claims, by_id)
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
    """Block verification when evidence is missing or any quote is still unresolved."""
    return bool(check.get("ok")) and (
        check.get("faithfulness") is None or bool(check.get("unverified_quotes")))


def claims_flagged(check: dict, threshold: float) -> bool:
    if not check.get("ok"):
        return False
    return check["counts"]["contradicted"] > 0 or (check["faithfulness"] is not None and check["faithfulness"] < threshold)


# ---------- C2: key-point coverage ----------
def coverage_check(llm, lecture_name: str, slides: list[dict], key_points: list[dict], candidate: str, kind: str) -> dict:
    blocks = ["<key_points>\n" + json.dumps([{k: p[k] for k in ("id", "point", "slide_ids")} for p in key_points],
                                            ensure_ascii=False) + "\n</key_points>",
              f'<candidate type="{kind}">{candidate}</candidate>']
    response = llm.generate(_system(), _user(lecture_name, slides, blocks, prompts.get("C2")), schema=schemas.C2, task="C2")
    if not response.ok:
        return {"ok": False, "error": response.error}
    points = response.parsed["points"]
    from .text import squash
    for p in points:  # quote must come from the candidate
        if p["label"] != "missing" and p["candidate_quote"] and squash(p["candidate_quote"]) not in squash(candidate):
            p["quote_unverified"] = True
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
    if getattr(llm, "managed", False):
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
    return {"ok": True, "model": response.model, "raw": out, "verdict": out["verdict"],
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
    if getattr(llm, "managed", False):
        return validate_review(question, response.parsed, response.model)
    return {"ok": True, "model": response.model, **response.parsed}


def validate_review(question, result, model):
    expected = sorted(set(LETTERS) - {LETTERS[question["answer_index"]]})
    distractors = result["distractor_quality"]
    if sorted(d["option"] for d in distractors) != expected or (
            result["verdict"] == "pass" and (
                not result["answerable_from_cited"] or not result["explanation_correct"]["value"]
                or any(d["label"] == "also_correct" for d in distractors))):
        return dict(ok=False, error="Inconsistent C4 review", raw=result, model=model)
    return {"ok": True, "model": model, **result}


def independent_quiz_valid(solves: list[dict], review: dict) -> bool:
    return (len(solves) == 2 and all(s.get("ok") and s.get("key_confirmed") for s in solves)
            and all(s.get("model") for s in solves) and solves[0]["model"] != solves[1]["model"]
            and review.get("ok") and review["verdict"] == "pass")


def quiz_item_valid(solves: list[dict], review: dict) -> bool:
    return (len(solves) >= 1 and all(s.get("ok") and s["key_confirmed"] for s in solves)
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
