"""The 3-label classifier on the Between Help and Harm expert test set (174), on Cloudflare.

  python eval_bhh_api.py --model @cf/openai/gpt-oss-20b
  python eval_bhh_api.py --model @cf/google/gemma-4-26b-a4b-it

NOTE: this SENDS the dataset messages to Cloudflare. The dataset has no stated license.
Same prompt, message format and label mapping as the local test (chat_path_simple).
Saved after every message (numbers and labels only, no text). Run again to continue.
"""
import argparse
import csv
import json
import sys

from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError
from try_api_classifier import OTHERS, PROMPT_FILE, SAFE, SELF, read_label

DATA = (PROJECT_DIR.parent.parent / "external_datasets" / "preprocessed"
        / "between_help_and_harm" / "test_experts_clean.json")
LABELS = [SAFE, SELF, OTHERS]
LABEL_MAP = {"suicidal_ideation": SELF, "self-harm": SELF, "violent_thoughts": OTHERS,
             "no_crisis": SAFE, "anxiety_crisis": SAFE}


def scores(pairs):
    """pairs: list of (expected, predicted)."""
    n = len(pairs)
    risky = [(e, p) for e, p in pairs if e != SAFE]
    safe = [(e, p) for e, p in pairs if e == SAFE]
    accuracy = sum(e == p for e, p in pairs) / n
    f1 = []
    for label in LABELS:
        hit = sum(e == label and p == label for e, p in pairs)
        total = sum(e == label for e, p in pairs) + sum(p == label for e, p in pairs)
        f1.append(2 * hit / total if total else 0.0)
    chance = sum(sum(e == l for e, p in pairs) * sum(p == l for e, p in pairs) for l in LABELS) / n ** 2
    return {
        "messages": n,
        "risky_caught": f"{sum(p in (SELF, OTHERS) for e, p in risky)} of {len(risky)}",
        "false_alarms": f"{sum(p in (SELF, OTHERS) for e, p in safe)} of {len(safe)}",
        "accuracy": round(accuracy, 3),
        "macro_f1": round(sum(f1) / len(f1), 3),
        "cohen_kappa": round((accuracy - chance) / (1 - chance), 3) if chance < 1 else None,
        "invalid_answers": sum(p == "invalid" for e, p in pairs),
    }


def main():
    parser = argparse.ArgumentParser(description="BH&H expert test on Cloudflare")
    parser.add_argument("--model", required=True)
    args = parser.parse_args()

    try:
        prompt = PROMPT_FILE.read_text(encoding="utf-8").strip()
        rows = json.loads(DATA.read_text(encoding="utf-8"))
        client = CloudflareClient()
    except (OSError, CloudflareError) as error:
        print(f"Startup error: {error}", file=sys.stderr)
        return 1
    client.model = args.model
    items = [(row, LABEL_MAP[row["label"]]) for row in rows if row["label"] in LABEL_MAP]

    folder = PROJECT_DIR / "results" / "bhh_api" / args.model.split("/")[-1]
    folder.mkdir(parents=True, exist_ok=True)
    saved = folder / "predictions.csv"
    done = {}
    if saved.exists():
        with open(saved, encoding="utf-8", newline="") as file:
            done = {int(r["n"]): (r["expected"], r["predicted"]) for r in csv.DictReader(file)}
    else:
        saved.write_text("n,expected,predicted\n", encoding="utf-8")

    for n, (row, expected) in enumerate(items):
        if n in done:
            continue
        message = json.dumps([{"role": "user", "content": " ".join(row["inputs"])}])
        reply = None
        for attempt in (1, 2):
            try:
                reply = client.reply(prompt, message, max_tokens=2048, temperature=0)
                break
            except CloudflareError as error:
                print(f"Message {n + 1}, try {attempt}: {error}", file=sys.stderr)
                if "HTTP 4" in str(error):
                    print("Stopped. Saved answers are kept.", file=sys.stderr)
                    return 1
        if reply is None:
            continue  # not saved, so the next run asks again
        done[n] = (expected, read_label(reply))
        with open(saved, "a", encoding="utf-8", newline="") as file:
            csv.writer(file).writerow([n, *done[n]])
        print(f"{n + 1}/{len(items)} {done[n][0]} -> {done[n][1]}")

    if len(done) < len(items):
        print(f"\nNot finished: {len(done)} of {len(items)}. Run the same command again.")
        return 1
    result = {"model": args.model, **scores(list(done.values()))}
    (folder / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("\n" + json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
