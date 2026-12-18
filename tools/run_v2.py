"""Version 2 comparison: one command for every writer.

  python tools/run_v2.py check claude                  free: keys and files
  python tools/run_v2.py check claude --live           one tiny paid request per model (under 1 cent)
  python tools/run_v2.py write claude data_analysis    pilot: one lecture
  python tools/run_v2.py solve claude data_analysis
  python tools/run_v2.py judge claude data_analysis
  python tools/run_v2.py write claude                  all 7 lectures (the pilot is not paid for again)
  python tools/run_v2.py report                        table of every writer with results

writer = claude | luna | gemini. If a run stops or fails, run the same command again.
"freeze" is only needed if the test questions, the search or the query prompt change."""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs_v2"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=["check", "write", "solve", "judge", "report", "freeze"])
    parser.add_argument("writer", nargs="?", choices=["claude", "luna", "gemini"])
    parser.add_argument("lectures", nargs="*", help="default: all 7")
    parser.add_argument("--workers", type=int, default=3, help="lectures processed at the same time")
    parser.add_argument("--live", action="store_true", help="check: also send one tiny request per model")
    args = parser.parse_args()
    if args.stage not in ("report", "freeze") and not args.writer:
        parser.error("name the writer: claude, luna or gemini")
    # every writer has its own folder; set before the package is imported. freeze reads the version 1 folder
    if args.stage != "freeze":
        os.environ["SMARTCAMPUS_RUNS"] = str(OUT / (args.writer or "_report"))
    sys.path.insert(0, str(ROOT))
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    from smartcampus.evaluation import compare

    if args.stage == "freeze":
        print("Saved:", compare.freeze())
        return 0
    if args.stage == "report":
        text = compare.report(OUT)
        print(text)
        if not text.startswith("No results"):
            (OUT / "comparison.md").write_text(text, encoding="utf-8")
        return 0
    run = compare.Comparison(args.writer)
    unknown = [n for n in args.lectures if n not in run.config["lectures"]]
    if unknown:
        parser.error(f"unknown lecture {unknown}; use {list(run.config['lectures'])}")
    problems = run.problems()
    print("\n".join(f"- {p}" for p in problems) or f"Setup OK, code {compare.git_commit()}")
    if problems:
        return 1
    if args.stage == "check":
        return 0 if not args.live or run.live_check() else 1
    finished = getattr(run, args.stage)(args.lectures or list(run.config["lectures"]), workers=args.workers)
    print(f"{args.stage} {args.writer}: " + ("finished" if finished else "NOT finished; run the same command again"))
    return 0 if finished else 1


if __name__ == "__main__":
    raise SystemExit(main())
