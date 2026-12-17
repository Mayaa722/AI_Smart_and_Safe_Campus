import argparse
import json
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "models" / "config.json"
NAMES = {0: "smoke", 1: "fire"}  # also the keys of each preset in config.json
COLORS = {0: (255, 170, 40), 1: (0, 0, 255)}
VIDEO_EXT = {".mp4", ".webm", ".mkv", ".avi", ".mov", ".m4v"}


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def add_model_args(ap, cfg):
    presets = sorted({p for m in cfg["models"].values() for p in m["presets"]})
    ap.add_argument("--model", choices=sorted(cfg["models"]), default=cfg["default_model"])
    ap.add_argument("--preset", choices=presets, default=cfg["default_preset"])


def select(cfg, name, preset):
    """Model paths and per-class thresholds for one model and preset from config.json."""
    m = cfg["models"][name]
    if preset not in m["presets"]:
        raise SystemExit(f"model {name} has no preset {preset}; it has: {', '.join(m['presets'])}")
    thr = m["presets"][preset]
    return {"name": name, "preset": preset, "imgsz": cfg["imgsz"],
            "thr": {c: float(thr[n]) for c, n in NAMES.items()},
            "pt": HERE / m["pt"], "openvino": HERE / m["openvino"]}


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
    print(f"{sel['name']}: {path.relative_to(HERE)} on {device} | {label(sel)}")
    return model, device


def detect(model, frame, sel, device):
    """Predict at the lower of the two thresholds, then drop boxes below their own class threshold."""
    thr = sel["thr"]
    t0 = time.perf_counter()
    r = model.predict(frame, conf=min(thr.values()), imgsz=sel["imgsz"], device=device, verbose=False)[0]
    ms = (time.perf_counter() - t0) * 1000
    boxes = [(int(c), float(p), *map(int, xy)) for *xy, p, c in r.boxes.data.tolist()]
    return [b for b in boxes if b[1] >= thr[b[0]]], ms


def draw(frame, boxes, title, fps, t_sec):
    out = frame.copy()
    for c, cf, x1, y1, x2, y2 in boxes:
        cv2.rectangle(out, (x1, y1), (x2, y2), COLORS[c], 2)
        txt = f"{NAMES[c]} {cf:.2f}"
        (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        cv2.rectangle(out, (x1, max(y1 - th - 6, 0)), (x1 + tw + 4, max(y1, th + 6)), COLORS[c], -1)
        cv2.putText(out, txt, (x1 + 2, max(y1 - 4, th + 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    alarm = bool(boxes)
    bar = (0, 0, 180) if alarm else (40, 40, 40)
    cv2.rectangle(out, (0, 0), (out.shape[1], 34), bar, -1)
    head = f"{title} | {fps:.1f} FPS (CPU) | t={int(t_sec // 60)}:{int(t_sec % 60):02d}" + (" | ALARM" if alarm else "")
    cv2.putText(out, head, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def list_videos(items):
    vids = []
    for it in items:
        p = Path(it)
        if p.is_dir():
            vids += sorted(v for v in p.iterdir() if v.suffix.lower() in VIDEO_EXT)
        elif p.suffix.lower() in VIDEO_EXT:
            vids.append(p)
    assert vids, "no videos found"
    return vids


def segments(duration, args):
    if args.clips > 0:
        n = args.clips
        length = min(args.clip_seconds, duration / n)
        starts = np.linspace(0, max(duration - length, 0), n)
        return [(float(s), float(s + length)) for s in starts]
    end = duration if args.max_seconds <= 0 else min(duration, args.start + args.max_seconds)
    return [(args.start, end)]


def run_video(args, sel, model, device, vid, out_dir):
    path = out_dir / f"{vid.stem}_pred.mp4"
    if path.exists() and not args.overwrite:
        print(f"\n{vid.name}: skipped, {path.name} already exists")
        return None

    cap = cv2.VideoCapture(str(vid))
    if not cap.isOpened():
        print(f"\n{vid.name}: COULD NOT OPEN (is the drive still connected?), skipped")
        return None
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25
    n_total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    duration = n_total / src_fps if n_total > 0 else 3600
    segs = segments(duration, args)
    print(f"\n{vid.name}: {duration:.0f} s at {src_fps:.1f} fps | parts: " +
          ", ".join(f"{int(a // 60)}:{int(a % 60):02d}-{int(b // 60)}:{int(b % 60):02d}" for a, b in segs))

    tmp = path.with_name(path.stem + "_partial.mp4")
    writer = None
    times, recent, alarms, n = [], deque(maxlen=30), 0, 0
    for a, b in segs:
        cap.set(cv2.CAP_PROP_POS_MSEC, a * 1000)
        while True:
            t_sec = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if t_sec >= b:
                break
            ok, frame = cap.read()
            if not ok:
                break
            boxes, ms = detect(model, frame, sel, device)
            times.append(ms)
            recent.append(ms)
            alarms += bool(boxes)
            out = draw(frame, boxes, label(sel), 1000 / np.mean(recent), t_sec)
            if writer is None:
                writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), src_fps, (out.shape[1], out.shape[0]))
            writer.write(out)
            n += 1
            if n % 50 == 0:
                print(f"  {n} frames | {1000 / np.mean(times):.1f} FPS")
    cap.release()
    if writer is None:
        return None
    writer.release()
    tmp.replace(path)
    print(f"  saved {path}")
    return {"video": vid.name, "frames": n, "ms": round(float(np.mean(times)), 1),
            "fps": round(1000 / float(np.mean(times)), 1), "alarm_pct": round(100 * alarms / n, 1)}


def offline(args, sel, model, device):
    out_dir = Path(args.out) if args.out else HERE / "demo_out" / sel["name"]
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = [r for vid in list_videos(args.videos) if (r := run_video(args, sel, model, device, vid, out_dir))]
    print(f"\nsummary ({label(sel)}, CPU, videos processed in this run):")
    for s in summary:
        print(f"  {s['video'][:45]:<45} {s['frames']:>5} frames | {s['ms']:>6} ms | "
              f"{s['fps']:>5} FPS | alarm on {s['alarm_pct']}% of frames")


def live(args, sel, model, device):
    vid = list_videos(args.videos)[0]
    cap = cv2.VideoCapture(str(vid))
    cap.set(cv2.CAP_PROP_POS_MSEC, args.start * 1000)
    recent = deque(maxlen=30)
    print(f"live: {label(sel)} on {vid.name} | press q to quit")
    while True:
        t_sec = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        ok, frame = cap.read()
        if not ok:
            break
        boxes, ms = detect(model, frame, sel, device)
        recent.append(ms)
        cv2.imshow("fire and smoke detection", draw(frame, boxes, label(sel), 1000 / np.mean(recent), t_sec))
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    cfg = load_config()
    ap = argparse.ArgumentParser()
    add_model_args(ap, cfg)
    ap.add_argument("--videos", nargs="+", default=[r"D:\scraped_fire\raw_videos\inference_videos_test"])
    ap.add_argument("--out", help="output folder (default: demo_out/<model>)")
    ap.add_argument("--clips", type=int, default=6)
    ap.add_argument("--clip-seconds", type=float, default=10)
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--max-seconds", type=float, default=60)
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--live", action="store_true", help="show the first video in a window instead of saving")
    args = ap.parse_args()

    sel = select(cfg, args.model, args.preset)
    model, device = load(sel)
    (live if args.live else offline)(args, sel, model, device)
