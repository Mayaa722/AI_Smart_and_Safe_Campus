"""Prints the smoke and fire confidences the model gives on your videos, to check the
low-confidence smoke threshold (LOW_CONFIDENCE_THRESHOLD, 0.40). It only reads the videos
and never changes any threshold.

Run from the safety_service folder:
    python scripts/smoke_confidences.py <video or folder> [more videos or folders]
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import ROOT, settings  # noqa: E402
from fire_smoke import Detector  # noqa: E402
from video import process  # noqa: E402

EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}


def low_threshold() -> float:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if (ROOT / ".env").is_file() else []:
        if line.startswith("LOW_CONFIDENCE_THRESHOLD="):
            return float(line.split("=", 1)[1])
    return float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.40"))


def videos(arguments):
    for argument in arguments:
        path = Path(argument)
        if path.is_dir():
            yield from sorted(p for p in path.iterdir() if p.suffix.lower() in EXTENSIONS)
        else:
            yield path


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    low = low_threshold()
    detector = Detector(settings.model_dir, settings.model_name or None, settings.model_preset or None,
                        settings.ov_device)
    print(f"low-confidence smoke threshold: {low:.2f} | sampling {settings.sample_fps:g} frames per second\n")
    print(f"{'video':<40} {'detected':<11} {'best fire':>9} {'best smoke':>10} {'seconds':>8}  smoke per second")
    for path in videos(sys.argv[1:]):
        t0 = time.perf_counter()
        r = process(path, detector.find, lambda *a: None, sample_fps=settings.sample_fps, max_seconds=10 ** 6)
        found = "/".join(k.lower() for k in ("FIRE", "SMOKE") if k in r.best) or "none"
        smoke = " ".join(f"{c:.2f}{'*' if c < low else ''}" for c in r.smoke_confidences)
        print(f"{path.name[:40]:<40} {found:<11} {r.best.get('FIRE', 0):>9.2f} {r.best.get('SMOKE', 0):>10.2f} "
              f"{time.perf_counter() - t0:>7.1f}s  {smoke}")
    print("\n* = below the low-confidence threshold: that smoke would only be logged, not sent for review")


if __name__ == "__main__":
    main()
