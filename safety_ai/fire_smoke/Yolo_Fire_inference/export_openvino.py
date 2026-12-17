"""Export a model from models/config.json to OpenVINO (same settings as the A+ export).
Run: python export_openvino.py --model studentA"""
import argparse
import shutil
from pathlib import Path

from ultralytics import YOLO

from inference_demo import load_config, select

cfg = load_config()
ap = argparse.ArgumentParser()
ap.add_argument("--model", choices=sorted(cfg["models"]), default=cfg["default_model"])
args = ap.parse_args()

sel = select(cfg, args.model, cfg["default_preset"])
dst = sel["openvino"]
if dst.exists():
    raise SystemExit(f"{dst} already exists; delete it first to export again")
# dynamic=True lets one export handle any frame shape at imgsz
made = Path(YOLO(str(sel["pt"])).export(format="openvino", dynamic=True, imgsz=sel["imgsz"])).resolve()
if made != dst.resolve():  # the export is written next to the .pt; use the folder name from config.json
    shutil.move(str(made), str(dst))
print("saved", dst)
