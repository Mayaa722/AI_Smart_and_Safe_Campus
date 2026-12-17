import sys
import shutil
from pathlib import Path

import pandas as pd

KAGGLE_ROOT = "/kaggle/input/datasets/nadaelghaweet/scraped-fire/scraped_fire/raw_videos"
LOCAL_ROOT = Path(r"D:\scraped_fire\raw_videos")
DEMO_DIR = LOCAL_ROOT / "inference_videos"
OUT_DIR = LOCAL_ROOT / "inference_videos_test"

sp = pd.read_csv("splits.csv")
sp["name"] = sp.path.str.split("/").str[-1]
sp["local"] = [LOCAL_ROOT / p.replace(KAGGLE_ROOT + "/", "").replace("/", "\\") for p in sp.path]
sp["exists"] = [p.exists() for p in sp.local]

print("videos currently in inference_videos:")
for f in sorted(DEMO_DIR.iterdir()) if DEMO_DIR.exists() else []:
    hit = sp[sp.name == f.name]
    print(f"  {f.name[:70]:<70} -> {hit.split.iloc[0] + ' (' + hit.video_id.iloc[0] + ')' if len(hit) else 'not found in splits.csv'}")

test = sp[sp.split == "test"].sort_values("duration_s")
print(f"\ntest videos: {len(test)} | found on disk: {int(test.exists.sum())}")
for r in test.itertuples():
    print(f"  {r.video_id} | {r.duration_s:6.0f} s | {r.folder:<18} | {'ok ' if r.exists else 'MISSING'} | {r.name[:60]}")

if len(sys.argv) > 1:
    ids = test[test.exists].video_id.tolist() if sys.argv[1] == "all" else sys.argv[1:]
    OUT_DIR.mkdir(exist_ok=True)
    copied, skipped = 0, 0
    for vid in ids:
        r = sp[sp.video_id == vid]
        assert len(r) and r.split.iloc[0] == "test", f"{vid} is not a test video"
        dst = OUT_DIR / r.name.iloc[0]
        if dst.exists():
            skipped += 1
            continue
        shutil.copy2(r.local.iloc[0], dst)
        copied += 1
        print("copied", vid, "->", dst)
    print(f"done: {copied} copied, {skipped} already there, {len(list(OUT_DIR.iterdir()))} files in {OUT_DIR}")