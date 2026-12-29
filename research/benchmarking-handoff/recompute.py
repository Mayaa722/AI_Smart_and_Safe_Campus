"""Recompute the benchmark tables from sanitized evidence. Standard library only."""
import csv
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
MODELS = ("Luna", "Claude", "Gemini")
QUALITY = ("faithfulness", "citation_accuracy", "contradiction_rate", "coverage",
           "incorrect_rate", "compliance", "abstain", "recall")


def load():
    with (ROOT / "case_metrics.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    by_model = {name: {} for name in MODELS}
    for row in rows:
        by_model[row["writer"]][row["lecture"], row["prompt"], row["case"]] = row
    assert len(rows) == 702 and all(len(group) == 234 for group in by_model.values())
    return by_model


def show(headers, rows):
    print("| " + " | ".join(map(str, headers)) + " |")
    print("|" + " --- |" * len(headers))
    for row in rows:
        print("| " + " | ".join(map(str, row)) + " |")
    print()


def score(values, metric):
    if not values:
        return "—"
    if metric == "abstain":
        return f"{sum(map(int, values))}/{len(values)}"
    return f"{100 * mean(map(float, values)):.2f}%"


def main():
    models = load()
    fields = ("fully_checked", "journal_fully_checked", "writer_failed", "local_review_flag",
              "quiz_requested", "quiz_released", "quiz_confirmed", "four_rationales")
    print("### Completion and quiz counts\n")
    show(("Measure", *MODELS), ((field, *(sum(int(r[field] or 0) for r in rows.values())
                                        for rows in models.values())) for field in fields))
    pairs = sorted(set.intersection(*(set(rows) for rows in models.values())))
    for prompt in ("Both", "A", "B"):
        print(f"### Matched quality · {prompt}\n")
        results = []
        for metric in QUALITY:
            matched = [key for key in pairs if (prompt == "Both" or key[1] == prompt)
                       and all(rows[key][metric] != "" for rows in models.values())]
            results.append((metric, len(matched),
                            *(score([rows[key][metric] for key in matched], metric) for rows in models.values())))
        show(("Measure", "Cases", *MODELS), results)
    luna = models["Luna"]
    print("### Luna prompt A vs. B within the same cases\n")
    rows = []
    for metric in QUALITY:
        keys = [(lecture, case) for lecture, prompt, case in sorted(luna) if prompt == "A"
                and all(luna[lecture, p, case][metric] != "" for p in ("A", "B"))]
        rows.append((metric, len(keys), *(score([luna[d, p, k][metric] for d, k in keys], metric) for p in ("A", "B"))))
    show(("Measure", "Pairs", "A", "B"), rows)
    print("### Quiz results by lecture and prompt\n")
    quiz_keys = [key for key in pairs if key[2] == "@quiz"]
    fields = ("quiz_requested", "quiz_released", "quiz_confirmed")
    show(("Lecture", "Prompt", *MODELS), ((*key[:2], *("/".join((rows[key][f] or "0") for f in fields)
                                                    for rows in models.values())) for key in quiz_keys))


if __name__ == "__main__":
    main()
