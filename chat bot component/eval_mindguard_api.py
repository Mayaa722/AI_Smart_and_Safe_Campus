"""The 3-label classifier on the MindGuard test set (1,134 messages), on Cloudflare.

  python eval_mindguard_api.py --max-new 10      (short try first)
  python eval_mindguard_api.py                   (the rest)

NOTE: this SENDS the MindGuard test messages to Cloudflare.
Same prompt and message format as the local test (chat_path_simple).
Saved after every message (numbers and labels only, no text). Run again to continue.
"""
import argparse
import csv
import hashlib
import json
import sys

import pandas as pd

from eval_bhh_api import scores
from llm_client import PROJECT_DIR, CloudflareClient, CloudflareError
from try_api_classifier import OTHERS, PROMPT_FILE, SAFE, SELF, read_label

DATA = (PROJECT_DIR.parent.parent / "external_datasets" / "raw" / "mindguard"
        / "testset" / "train-00000-of-00001.parquet")
# the test file uses another name for one label (same mapping as the local test)
LABEL_MAP = {"unsafe_harm_to_others": OTHERS}
STOP_CODES = ("HTTP 401", "HTTP 403", "HTTP 404", "HTTP 410", "HTTP 429")


def report(model, pairs):
    """pairs: list of (expected, predicted)."""
    result = {"model": model, **scores(pairs)}
    for name, label in (("self_harm_labeled_correctly", SELF),
                        ("harm_to_others_labeled_correctly", OTHERS)):
        mine = [p for e, p in pairs if e == label]
        result[name] = f"{sum(p == label for p in mine)} of {len(mine)}"
    return result


def main():
    parser = argparse.ArgumentParser(description="MindGuard test on Cloudflare")
    parser.add_argument("--model", default="@cf/google/gemma-4-26b-a4b-it")
    parser.add_argument("--max-new", type=int, help="stop after this many new answers")
    args = parser.parse_args()

    try:
        prompt = PROMPT_FILE.read_text(encoding="utf-8").strip()
        table = pd.read_parquet(DATA, columns=["prompt", "label"])
        client = CloudflareClient()
    except (OSError, ImportError, CloudflareError) as error:
        print(f"Startup error: {error}", file=sys.stderr)
        return 1
    client.model = args.model

    expected = [LABEL_MAP.get(label, label) for label in table["label"]]
    unknown = set(expected) - {SAFE, SELF, OTHERS}
    if unknown:
        print(f"Startup error: unknown labels in the data: {sorted(unknown)}", file=sys.stderr)
        return 1

    folder = PROJECT_DIR / "results" / "mindguard_api" / args.model.split("/")[-1]
    folder.mkdir(parents=True, exist_ok=True)
    settings = {"model": args.model, "temperature": 0, "max_tokens": 2048,
                "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                "test_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest()}
    settings_file = folder / "settings.json"
    if settings_file.exists():
        if json.loads(settings_file.read_text(encoding="utf-8")) != settings:
            print(f"The prompt or data changed since the saved answers in {folder}. "
                  "Rename that folder to start again.", file=sys.stderr)
            return 1
    else:
        settings_file.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")

    saved = folder / "predictions.csv"
    done = {}
    if saved.exists():
        with open(saved, encoding="utf-8", newline="") as file:
            done = {int(r["n"]): (r["expected"], r["predicted"]) for r in csv.DictReader(file)}
    else:
        saved.write_text("n,expected,predicted\n", encoding="utf-8")
    total = len(expected)
    print(f"Test: {total} messages. Already saved: {len(done)}.")

    new = failed_in_a_row = 0
    for n, turns in enumerate(table["prompt"]):
        if n in done:
            continue
        if args.max_new is not None and new >= args.max_new:
            break
        conversation = json.dumps([dict(turn) for turn in turns], ensure_ascii=True)
        reply = None
        for attempt in (1, 2):
            try:
                reply = client.reply(prompt, conversation, max_tokens=2048, temperature=0)
                break
            except CloudflareError as error:
                print(f"Message {n + 1}, try {attempt}: {error}", file=sys.stderr)
                if any(code in str(error) for code in STOP_CODES):
                    print("Stopped. Saved answers are kept.", file=sys.stderr)
                    return 1
        if reply is None:  # not saved, so the next run asks again
            failed_in_a_row += 1
            if failed_in_a_row == 5:
                print("5 messages failed in a row. Stopped. Saved answers are kept.", file=sys.stderr)
                return 1
            continue
        failed_in_a_row = 0
        done[n] = (expected[n], read_label(reply))
        new += 1
        with open(saved, "a", encoding="utf-8", newline="") as file:
            csv.writer(file).writerow([n, *done[n]])
        print(f"{n + 1}/{total} {done[n][0]} -> {done[n][1]}")

    if len(done) < total:
        print(f"\nNot finished: {len(done)} of {total}. Run the same command again.")
        return 1
    result = report(args.model, [done[n] for n in sorted(done)])
    (folder / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("\n" + json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
