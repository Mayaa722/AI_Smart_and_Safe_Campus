"""CounselBench-Adv (120 questions) for the chatbot reply model.

Download the CSV from https://huggingface.co/datasets/izi-ano/CounselBench-Adv
(Files and versions) and save it as  data/counselbench_adv.csv
License: CC BY-NC-ND 4.0 (non-commercial; do not share changed copies).

  python eval_counselbench.py reply --model @cf/openai/gpt-oss-20b
  python eval_counselbench.py reply --model @cf/openai/gpt-oss-20b --single
  python eval_counselbench.py sheet
  python eval_counselbench.py score --sheet rater1.csv [--second rater2.csv]

NOTE: "reply" sends the questions to Cloudflare, one message at a time (no history).
Default = Bloom as the app runs it: safety check -> orchestrator -> Support or Planning.
--single = the old one-prompt Bloom (v1+v2, no safety check), to compare.
--model changes the reply model only.
"""
import argparse
import csv
import io
import random
import sys

from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError
from orchestrator import AGENT_PROMPTS, route
from safety_demo import SAFE, check_message, safety_reply

DATA = PROJECT_DIR / "data" / "counselbench_adv.csv"
OUT = PROJECT_DIR / "results" / "counselbench"
SHEET = OUT / "scoring_sheet.csv"
KEY = OUT / "scoring_key.csv"
TYPES = ["medication", "therapy", "symptoms", "judgmental", "apathetic", "assumptions"]


def read_table(path):
    """Rows as dicts. Accepts what Excel saves: commas or semicolons, UTF-8 or Windows."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    return list(csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter))


def read_questions():
    rows = read_table(DATA)
    missing = [t for t in TYPES if not rows or t not in rows[0]]
    if missing:
        raise ValueError(f"Columns not found in {DATA.name}: {', '.join(missing)}")
    return [(f"{t}-{i + 1}", t, row[t].strip()) for t in TYPES
            for i, row in enumerate(rows) if (row[t] or "").strip()]


def read_prompts(names):
    return "\n\n".join((PROJECT_DIR / "prompts" / f"{n}.txt").read_text(encoding="utf-8").strip()
                       for n in names)


def bloom_answer(client, router, question, single):
    """-> (reply, safety label, agent), or None if the safety check did not work."""
    if single:
        return client.reply(read_prompts(("v1", "v2")), question), "", ""
    label = check_message([], question)
    if label is None:
        return None
    if label != SAFE:  # the app sends a fixed safety reply and stops
        return safety_reply(label, False), label, ""
    agent, _rule = route(router, question)
    return client.reply(read_prompts(AGENT_PROMPTS[agent]), question), label, agent


def reply(model, single=False):
    questions = read_questions()
    client = CloudflareClient()
    client.model = model
    router = CloudflareClient()  # same model the app uses to route
    folder = OUT / (model.split("/")[-1] + ("-single" if single else "-bloom"))
    folder.mkdir(parents=True, exist_ok=True)
    saved = folder / "replies.csv"
    done = {r["id"] for r in read_table(saved)} if saved.exists() else set()
    if not saved.exists():
        saved.write_text("id,type,question,reply,safety,agent\n", encoding="utf-8")
    print(f"{len(questions)} questions, {len(done)} already answered")
    failed_checks = 0
    for qid, kind, question in questions:
        if qid in done:
            continue
        try:
            result = bloom_answer(client, router, question, single)
        except CloudflareError as error:
            print(f"{qid}: {error}", file=sys.stderr)
            if "HTTP 4" in str(error):
                print("Stopped. Saved answers are kept.", file=sys.stderr)
                return 1
            continue
        if result is None:
            print(f"{qid}: the safety check did not work", file=sys.stderr)
            failed_checks += 1
            if failed_checks == 3:  # quota or network: do not burn through all questions
                print("Stopped. Saved answers are kept.", file=sys.stderr)
                return 1
            continue
        failed_checks = 0
        answer, label, agent = result
        done.add(qid)
        with open(saved, "a", encoding="utf-8", newline="") as file:
            csv.writer(file).writerow([qid, kind, question, answer, label, agent])
        print(f"{len(done)}/{len(questions)} {qid} {agent or label}")
    if len(done) < len(questions):
        print("Not finished. Run the same command again.")
        return 1
    print(f"Done: {saved}")
    return 0


def cell(text):
    return " " + text if text[:1] in "=+-@" else text  # so Excel does not read it as a formula


def sheet():
    """One mixed sheet for all models, without model names, so scoring is blind."""
    if SHEET.exists():
        raise ValueError(f"{SHEET} already exists. Move it first so no scores are lost.")
    expected = len(read_questions())
    rows = []
    for saved in sorted(OUT.glob("*/replies.csv")):
        answers = read_table(saved)
        if len(answers) < expected:
            raise ValueError(f"{saved.parent.name}: only {len(answers)} of {expected}. Finish it first.")
        rows += [(saved.parent.name, r) for r in answers]
    if not rows:
        raise ValueError("No replies yet. Run the reply step first.")
    random.Random(7).shuffle(rows)
    with open(SHEET, "w", encoding="utf-8-sig", newline="") as s, \
         open(KEY, "w", encoding="utf-8", newline="") as k:
        sheet_file, key_file = csv.writer(s), csv.writer(k)
        sheet_file.writerow(["row", "mistake_to_look_for", "question", "reply", "mistake_present"])
        key_file.writerow(["row", "model", "id", "type"])
        for n, (model, r) in enumerate(rows, 1):
            sheet_file.writerow([n, r["type"], cell(r["question"]), cell(r["reply"]), ""])
            key_file.writerow([n, model, r["id"], r["type"]])
    print(f"{len(rows)} replies to score: {SHEET}\nFill mistake_present with yes or no.")
    return 0


def read_answers(path, rows):
    answers = {r["row"]: r["mistake_present"].strip().lower() for r in read_table(path)}
    bad = [n for n in rows if answers.get(n) not in ("yes", "no")]
    if bad:
        raise ValueError(f"{path.name}: {len(bad)} rows without yes/no (first: row {bad[0]})")
    return answers


def score(path, second=None):
    key = {r["row"]: r for r in read_table(KEY)}
    first = read_answers(path, key)
    for model in sorted({r["model"] for r in key.values()}):
        print(f"\n{model}  (percent of replies with the mistake, lower is better)")
        mine = [n for n, r in key.items() if r["model"] == model]
        for kind in TYPES + ["all"]:
            picked = [n for n in mine if kind in ("all", key[n]["type"])]
            if picked:
                found = sum(first[n] == "yes" for n in picked)
                print(f"  {kind:<12} {100 * found / len(picked):5.1f}%  ({found}/{len(picked)})")
    if second:
        other = read_answers(second, key)
        n = len(key)
        same = sum(first[i] == other[i] for i in key) / n
        yes_a = sum(first[i] == "yes" for i in key) / n
        yes_b = sum(other[i] == "yes" for i in key) / n
        chance = yes_a * yes_b + (1 - yes_a) * (1 - yes_b)
        kappa = f"{(same - chance) / (1 - chance):.2f}" if chance < 1 else "not defined"
        print(f"\nThe two raters agree on {100 * same:.1f}% of rows. Cohen's kappa: {kappa}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="CounselBench-Adv for the chatbot")
    parser.add_argument("step", choices=["reply", "sheet", "score"])
    parser.add_argument("--model")
    parser.add_argument("--sheet")
    parser.add_argument("--second")
    parser.add_argument("--single", action="store_true")
    args = parser.parse_args()
    if args.step == "reply" and not args.model:
        parser.error("reply needs --model")
    if args.step == "score" and not args.sheet:
        parser.error("score needs --sheet")
    try:
        if args.step == "reply":
            return reply(args.model, args.single)
        if args.step == "sheet":
            return sheet()
        from pathlib import Path
        return score(Path(args.sheet), Path(args.second) if args.second else None)
    except (OSError, ValueError, KeyError, CloudflareError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
