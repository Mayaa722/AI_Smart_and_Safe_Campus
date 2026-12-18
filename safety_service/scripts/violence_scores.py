"""Scores a folder of videos with the violence model, to compare with the research notebook.

Run from the safety_service folder:
    python scripts/violence_scores.py <folder>                  one window from the middle, as the notebook
    python scripts/violence_scores.py <folder> --windows        the highest of all windows, as the app
    python scripts/violence_scores.py <folder> --device cuda    GPU in half precision, as the notebook
    python scripts/violence_scores.py <folder> --csv scores.csv also save the table

The videos are only read. "notebook state" uses the notebook's own rule: F = fight, LVG = violent crowd,
N = normal, LPG = peaceful crowd, UNKNOWN = within 0.08 of the threshold on either side.
"""
import argparse
import csv
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402
from violence import NO_VIOLENCE, ViolenceModel, ViolenceScan, calibrated_tau, final_state  # noqa: E402
from violence_notebook import fuse_four_state_campus  # noqa: E402

EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}
COLUMNS = ["video", "raw score", "calibrated score", "people count", "final state", "notebook state", "second"]


def best_window(model, path):
    """The window with the highest score (if possible one with enough people, as the app), and the highest people count of the whole video."""
    cap = cv2.VideoCapture(str(path))
    fps, total = cap.get(cv2.CAP_PROP_FPS) or 25, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    scores = []
    scan = ViolenceScan(model, fps, total, lambda score, frame: scores.append(score))
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        scan.add(n, frame)
        n += 1
    cap.release()
    scan.finish()
    if not scores:
        raise IOError("no frames could be read")
    enough = [s for s in scores if s.people >= settings.violence_min_persons]
    return max(enough or scores, key=lambda s: s.calibrated), scan.max_people


def row(model, path, windows: bool, crowd: int) -> list:
    try:
        if windows:
            score, people = best_window(model, path)
        else:
            score = model.score_center(path)
            people = score.people
    except Exception as error:
        return [path.name, "", "", "", f"could not be read ({error})", "", ""]
    state = final_state(score.calibrated, settings.violence_threshold, settings.violence_borderline_margin)
    if state != NO_VIOLENCE and score.people < settings.violence_min_persons:
        state += " (too few people, only logged)"
    theirs = fuse_four_state_campus(score.calibrated, calibrated_tau(), score.people_median, score.people, crowd)
    return [path.name, f"{score.raw:.4f}", f"{score.calibrated:.4f}", people,
            state + (" (crowded)" if people >= crowd else ""), theirs["state"], f"{score.offset:.2f}"]


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--csv", type=Path)
    options = parser.parse_args(arguments)
    if not options.folder.is_dir():
        raise SystemExit(f"Not a folder: {options.folder}")
    videos = sorted(p for p in options.folder.iterdir() if p.suffix.lower() in EXTENSIONS)
    if not videos:
        raise SystemExit(f"No videos ({', '.join(sorted(EXTENSIONS))}) in {options.folder}")

    model = ViolenceModel(settings.violence_model_dir, options.device)
    print(f"Exp C on {options.device} | threshold {settings.violence_threshold:.5f} | "
          f"{'highest of all windows' if options.windows else 'middle window, as the notebook'}\n")
    widths = [40, 10, 17, 13, 54, 15, 8]

    def show(values):
        print(" ".join(str(v)[:w].ljust(w) for v, w in zip(values, widths)).rstrip(), flush=True)

    show(COLUMNS)
    rows = []
    for path in videos:
        rows.append(row(model, path, options.windows, settings.crowd_threshold))
        show(rows[-1])
    if options.csv:
        with options.csv.open("w", newline="", encoding="utf-8-sig") as file:
            csv.writer(file).writerows([COLUMNS, *rows])
        print(f"\nSaved to {options.csv}")


if __name__ == "__main__":
    main()
