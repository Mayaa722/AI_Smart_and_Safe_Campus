"""Scores a folder of videos with the violence model, to compare with the research notebook.

Run from the safety_service folder:
    python scripts/violence_scores.py <folder>                  one window from the middle, as the notebook
    python scripts/violence_scores.py <folder> --windows        all windows, with the rules of the app
    python scripts/violence_scores.py <folder> --model s3d      an older model (backup) with its own rules, or expC
    python scripts/violence_scores.py <folder> --device cuda    GPU in half precision, as the notebook
    python scripts/violence_scores.py <folder> --csv scores.csv also save the table

The videos are only read. "notebook state": F = fight, LVG = violent group, N = normal, LPG = peaceful group,
UNKNOWN = borderline. "model alone" ignores the people rule. The fire rule needs the backend, so it is not used here.
"""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402
from violence import ViolenceScan, load_model, score_center  # noqa: E402
from violence_rules import BORDERLINE, NO_VIOLENCE, TOO_FEW, VIOLENCE, Confirmation, Rules  # noqa: E402

EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}
COLUMNS = ["video", "raw score", "calibrated score", "people count", "final state", "model alone", "notebook state",
           "second"]
STRENGTH = [NO_VIOLENCE, TOO_FEW, BORDERLINE, VIOLENCE]
S3D_RULES = Rules(floor=0.37, alert=0.53, fast=0.80, nobody=0.80, one_person=0.59)
# The oldest model with the rules it had: violence from 0.49306 in any window, at least 2 people
EXPC_RULES = Rules(floor=0.49306 - 0.08, alert=0.49306, fast=0.49306, nobody=2, one_person=2)


def all_windows(model, path, rules: Rules):
    """The window with the strongest result, then the highest score. Also the highest people count."""
    cap = cv2.VideoCapture(str(path))
    fps, total = cap.get(cv2.CAP_PROP_FPS) or 25, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    confirmation, results = Confirmation(rules), []

    def on_window(score, frame):
        confirmed = confirmation.add(score.calibrated, score.people, score.offset)
        results.append((score, rules.state(score.calibrated, score.people, confirmed)))

    scan = ViolenceScan(model, fps, total, on_window)
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        scan.add(n, frame)
        n += 1
    cap.release()
    scan.finish()
    if not results:
        raise IOError("no frames could be read")
    score, state = max(results, key=lambda r: (STRENGTH.index(r[1]), r[0].calibrated))
    return score, state, scan.max_people


def notebook_state(score, rules: Rules) -> str:
    if rules.floor <= score.calibrated < rules.alert:
        return "UNKNOWN"
    if score.calibrated >= rules.alert:
        return "LVG" if score.has_group else "F"
    return "LPG" if score.has_group else "N"


def row(model, path, windows: bool, crowd: int, rules: Rules) -> list:
    try:
        if windows:
            score, state, people = all_windows(model, path, rules)
        else:
            score = score_center(model, path)
            # One window cannot be confirmed by a second one, so the alert score decides here
            state, people = rules.state(score.calibrated, score.people, score.calibrated >= rules.alert), score.people
    except Exception as error:
        return [path.name, "", "", "", f"could not be read ({error})", "", "", ""]
    alone = (VIOLENCE if score.calibrated >= rules.alert else
             BORDERLINE if score.calibrated >= rules.floor else NO_VIOLENCE)
    return [path.name, f"{score.raw:.4f}", f"{score.calibrated:.4f}", people,
            state + (" (crowded)" if people >= crowd else ""), alone, notebook_state(score, rules),
            f"{score.offset:.2f}"]


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--model", choices=["mnv4", "s3d", "expC"], default=settings.violence_model)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--csv", type=Path)
    options = parser.parse_args(arguments)
    if not options.folder.is_dir():
        raise SystemExit(f"Not a folder: {options.folder}")
    videos = sorted(p for p in options.folder.iterdir() if p.suffix.lower() in EXTENSIONS)
    if not videos:
        raise SystemExit(f"No videos ({', '.join(sorted(EXTENSIONS))}) in {options.folder}")

    rules = {"s3d": S3D_RULES, "expC": EXPC_RULES}.get(options.model) or Rules.of(settings)
    model = load_model(options.model, settings.violence_model_dir, options.device, rules.alert)
    print(f"{options.model} on {options.device} | violence from {rules.alert:g}, borderline from {rules.floor:g} | "
          f"{'all windows, as the app' if options.windows else 'middle window, as the notebook'}\n")
    widths = [40, 10, 17, 13, 40, 25, 15, 8]

    def show(values):
        print(" ".join(str(v)[:w].ljust(w) for v, w in zip(values, widths)).rstrip(), flush=True)

    show(COLUMNS)
    rows = []
    for path in videos:
        rows.append(row(model, path, options.windows, settings.crowd_threshold, rules))
        show(rows[-1])
    for title, column in (("Final state", 4), ("Model alone", 5)):
        counts = Counter(r[column].replace(" (crowded)", "") for r in rows if r[1])
        print(f"\n{title}, {sum(counts.values())} videos: "
              + ", ".join(f"{state} {counts[state]}" for state in reversed(STRENGTH) if counts[state]), end="")
    print()
    if options.csv:
        with options.csv.open("w", newline="", encoding="utf-8-sig") as file:
            csv.writer(file).writerows([COLUMNS, *rows])
        print(f"\nSaved to {options.csv}")


if __name__ == "__main__":
    main()
