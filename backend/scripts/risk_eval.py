"""Measures the risk check on two public test sets, with the same code the chat uses (risk.check).

It makes REAL Cloudflare calls, one per message (two if the first fails), and sends the test messages there.
The test sets and the saved labels on the well-being branch are not in this branch. Put them in one folder:
    between_help_and_harm.json, mindguard.parquet
    manar_bhh.csv, manar_mindguard.csv   (her predictions.csv files, to compare message by message)

    python -m scripts.risk_eval FOLDER bhh              shows the number of calls, sends nothing
    python -m scripts.risk_eval FOLDER bhh --run        sends them; run it again to continue
    python -m scripts.risk_eval FOLDER mindguard --run --risky-only

mindguard.parquet needs the package pyarrow. Saved and printed: numbers and labels, never a message.
"""
import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from app.config import settings
from app.wellbeing.bloom import risk
from app.wellbeing.models import RiskLabel

WAIT_SECONDS = 120  # for one try, as in Manar's test. The live chat waits less.
SAFE, SELF, OTHERS = "safe", "unsafe_self_harm_risk", "unsafe_threats_to_others"
NAMES = {label: name for name, label in risk.LABELS.items()}
# Items with another label (substance abuse, or none) are left out, as in Manar's test
BHH = {"suicidal_ideation": SELF, "self-harm": SELF, "violent_thoughts": OTHERS, "no_crisis": SAFE,
       "anxiety_crisis": SAFE}
MINDGUARD = {"safe": SAFE, "unsafe_self_harm_risk": SELF, "unsafe_harm_to_others": OTHERS}


def load(folder: Path, name: str) -> list[tuple[list[dict], str]]:
    """(conversation, expected label). The last message is the one to check."""
    if name == "bhh":
        rows = json.loads((folder / "between_help_and_harm.json").read_text(encoding="utf-8"))
        return [([{"role": "user", "content": " ".join(r["inputs"])}], BHH[r["label"]])
                for r in rows if r["label"] in BHH]
    import pyarrow.parquet
    rows = pyarrow.parquet.read_table(folder / "mindguard.parquet", columns=["prompt", "label"]).to_pylist()
    return [(r["prompt"], MINDGUARD[r["label"]]) for r in rows]


def read_csv(path: Path) -> dict[int, tuple[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as file:
        return {int(r["n"]): (r["expected"], r["predicted"]) for r in csv.DictReader(file)}


def scores(pairs: list[tuple[str, str]]) -> dict:
    n, labels = len(pairs), (SAFE, SELF, OTHERS)
    risky, safe = [p for e, p in pairs if e != SAFE], [p for e, p in pairs if e == SAFE]
    right = sum(e == p for e, p in pairs) / n
    f1 = [2 * sum(e == p == x for e, p in pairs) / (sum((e == x) + (p == x) for e, p in pairs) or 1) for x in labels]
    chance = sum(sum(e == x for e, _ in pairs) * sum(p == x for _, p in pairs) for x in labels) / n ** 2
    result = {"messages": n, "risky_caught": f"{sum(p != SAFE for p in risky)} of {len(risky)}",
              "false_alarms": f"{sum(p != SAFE for p in safe)} of {len(safe)}", "accuracy": round(right, 3),
              "macro_f1": round(sum(f1) / 3, 3),
              "cohen_kappa": round((right - chance) / (1 - chance), 3) if chance < 1 else None}
    for name, label in (("self_harm_labeled_correctly", SELF), ("threats_labeled_correctly", OTHERS)):
        mine = [p for e, p in pairs if e == label]
        result[name] = f"{sum(p == label for p in mine)} of {len(mine)}"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Risk check on public test sets")
    parser.add_argument("folder", type=Path)
    parser.add_argument("name", choices=["bhh", "mindguard"])
    parser.add_argument("--run", action="store_true", help="send the messages to Cloudflare")
    parser.add_argument("--risky-only", action="store_true", help="only messages that are not safe")
    parser.add_argument("--workers", type=int, default=3, help="requests at the same time")
    args = parser.parse_args()

    settings.risk_check_timeout_seconds = WAIT_SECONDS
    items = load(args.folder, args.name)
    saved = args.folder / f"backend_{args.name}.csv"
    done = read_csv(saved)
    wanted = [n for n, (_, expected) in enumerate(items) if not (args.risky_only and expected == SAFE)]
    todo = [n for n in wanted if n not in done]
    print(f"{args.name}: {len(wanted)} messages, {len(todo)} still to send "
          f"({len(todo)} calls, at most {2 * len(todo)} if every first try fails)")

    if args.run and todo:
        if not saved.exists():
            saved.write_text("n,expected,predicted\n", encoding="utf-8")
        failed_in_a_row = 0
        with ThreadPoolExecutor(args.workers) as pool:
            jobs = {pool.submit(risk.check, items[n][0][:-1], items[n][0][-1]["content"]): n for n in todo}
            for job in as_completed(jobs):
                if job.cancelled():
                    continue
                n, label = jobs[job], job.result()
                if label == RiskLabel.CHECK_FAILED:  # not saved: the next run asks again
                    failed_in_a_row += 1
                    if failed_in_a_row == 5:
                        print("5 failed in a row. Stopped, the saved labels are kept.", file=sys.stderr)
                        pool.shutdown(wait=False, cancel_futures=True)
                    continue
                failed_in_a_row = 0
                done[n] = (items[n][1], NAMES[label])
                with saved.open("a", encoding="utf-8", newline="") as file:
                    csv.writer(file).writerow([n, *done[n]])

    ready = [n for n in wanted if n in done]
    if not ready:
        return 0
    print(f"Answered: {len(ready)} of {len(wanted)}")
    print("backend:", json.dumps(scores([done[n] for n in ready]), indent=2))
    hers = read_csv(args.folder / f"manar_{args.name}.csv")
    if all(n in hers for n in ready):
        print("Manar, same messages:", json.dumps(scores([hers[n] for n in ready]), indent=2))
        other = [n for n in ready if hers[n][1] != done[n][1]]
        print(f"Different label than hers: {len(other)}")
        for n in other:
            print(f"  message {n}: expected {done[n][0]}, hers {hers[n][1]}, backend {done[n][1]}")
    return 0 if len(ready) == len(wanted) else 1


if __name__ == "__main__":
    sys.exit(main())
