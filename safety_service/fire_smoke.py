"""Fire and smoke model (studentA), with the thresholds of models/config.json.

NAMES, select(), load() and detect() are copied from
safety_ai/fire_smoke/Yolo_Fire_inference/inference_demo.py (branch fire-smoke/inference-demo).
Only the file paths changed: the model folder comes from MODEL_DIR instead of the demo folder.
detect() is unchanged, so results match the demo on the same frames.
"""
import json
import time
from pathlib import Path

import numpy as np
from ultralytics import YOLO

NAMES = {0: "smoke", 1: "fire"}  # also the keys of each preset in config.json


def load_config(model_dir: Path) -> dict:
    return json.loads((model_dir / "config.json").read_text(encoding="utf-8"))


def select(cfg, name, preset, model_dir: Path):
    """Model paths and per-class thresholds for one model and preset from config.json."""
    m = cfg["models"][name]
    if preset not in m["presets"]:
        raise SystemExit(f"model {name} has no preset {preset}; it has: {', '.join(m['presets'])}")
    thr = m["presets"][preset]
    return {"name": name, "preset": preset, "imgsz": cfg["imgsz"],
            "thr": {c: float(thr[n]) for c, n in NAMES.items()},
            "pt": model_dir / Path(m["pt"]).name, "openvino": model_dir / Path(m["openvino"]).name}


def label(sel):
    t = sel["thr"]
    return f"{sel['name']} | {sel['preset']} | fire {t[1]:.2f} smoke {t[0]:.2f}"


def load(sel, ov_device="intel:cpu"):
    """Use the model's OpenVINO folder when it exists, otherwise its .pt file. Returns (model, device)."""
    use_ov = sel["openvino"].is_dir()
    path = sel["openvino"] if use_ov else sel["pt"]
    model = YOLO(str(path), task="detect")
    names = {int(k): v for k, v in model.names.items()}
    assert names == NAMES, f"{path}: classes are {names}, expected {NAMES}"
    device = ov_device if use_ov else "cpu"
    print(f"{sel['name']}: {path.name} on {device} | {label(sel)}")
    return model, device


def detect(model, frame, sel, device):
    """Predict at the lower of the two thresholds, then drop boxes below their own class threshold."""
    thr = sel["thr"]
    t0 = time.perf_counter()
    r = model.predict(frame, conf=min(thr.values()), imgsz=sel["imgsz"], device=device, verbose=False)[0]
    ms = (time.perf_counter() - t0) * 1000
    boxes = [(int(c), float(p), *map(int, xy)) for *xy, p, c in r.boxes.data.tolist()]
    return [b for b in boxes if b[1] >= thr[b[0]]], ms


def default_ov_device() -> str:
    """Same choice as the Flask demo: the built-in Intel GPU when there is one, otherwise the CPU."""
    import openvino as ov
    return "intel:gpu" if any(d.startswith("GPU") for d in ov.Core().available_devices) else "intel:cpu"


class Detector:
    """The loaded model. find(frame) returns the boxes that pass their class threshold."""

    def __init__(self, model_dir: Path, name: str | None, preset: str | None, ov_device: str = "auto"):
        config_file = model_dir / "config.json"
        if not config_file.is_file():
            raise SystemExit(f"Model not found: {config_file} is missing. See the README (Safety AI service).")
        cfg = load_config(model_dir)
        self.sel = select(cfg, name or cfg["default_model"], preset or cfg["default_preset"], model_dir)
        if not self.sel["openvino"].is_dir() and not self.sel["pt"].is_file():
            raise SystemExit(f"Model files not found in {model_dir}. See the README (Safety AI service).")
        self.model, self.device = load(self.sel, default_ov_device() if ov_device == "auto" else ov_device)
        self.last_ms = 0.0
        # The first frame of each shape is slow (the model is compiled then), so do it now and not on a live
        # camera or an uploaded video: 4:3 as webcams, wide, and upright as phones.
        for height, width in ((480, 640), (720, 1280), (1280, 720)):
            self.find(np.zeros((height, width, 3), np.uint8))

    def find(self, frame):
        boxes, self.last_ms = detect(self.model, frame, self.sel, self.device)
        return boxes
