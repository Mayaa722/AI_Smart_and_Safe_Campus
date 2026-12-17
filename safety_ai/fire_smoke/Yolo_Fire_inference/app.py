"""Simple fire/smoke UI. Run: python app.py [--model studentA] [--preset fa_5]  ->  open http://127.0.0.1:5000
Model, preset and thresholds come from models/config.json."""
import argparse
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import cv2
import numpy as np
import openvino as ov
from flask import Flask, Response, abort, jsonify, request, send_file

from inference_demo import COLORS, NAMES, VIDEO_EXT, add_model_args, detect, label, load, load_config, select

HERE = Path(__file__).resolve().parent
OUT = HERE / "ui_out"
OUT.mkdir(exist_ok=True)
MAX_SIDE = 1280  # bigger frames are shrunk to keep drawing and saving fast

app = Flask(__name__)
# The built-in Intel GPU is much faster than the CPU; OpenVINO models use it when there is one
OV_DEVICE = "intel:gpu" if any(d.startswith("GPU") for d in ov.Core().available_devices) else "intel:cpu"
SEL, MODEL, DEVICE = None, None, None  # set at startup from config.json and the command line
lock = threading.Lock()  # one job at a time
status = {}
current = {"job": None}  # changing this stops the running job


def every_n():  # how often to run detection on an uploaded video
    return min(max(request.args.get("every", 3, int), 1), 30)


def find(frame):
    return detect(MODEL, frame, SEL, DEVICE)[0]


def draw(frame, boxes):
    s = max(frame.shape[:2]) / 1000  # scale lines and text with the frame
    line, font, size = max(2, round(3 * s)), cv2.FONT_HERSHEY_SIMPLEX, max(0.45, 0.7 * s)
    for c, p, x1, y1, x2, y2 in boxes:
        text = f"{NAMES[c]} {p:.0%}"
        (w, h), _ = cv2.getTextSize(text, font, size, 1)
        top = max(y1 - h - 10, 0)
        cv2.rectangle(frame, (x1, y1), (x2, y2), COLORS[c], line)
        cv2.rectangle(frame, (x1, top), (x1 + w + 10, top + h + 10), COLORS[c], -1)
        cv2.putText(frame, text, (x1 + 5, top + h + 4), font, size, (255, 255, 255), 1, cv2.LINE_AA)
    return frame


def speed(times):  # real frames per second, including reading, drawing and saving
    return (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else 0


def shrink(frame):
    s = MAX_SIDE / max(frame.shape[:2])
    return cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else frame


def jpeg(frame):
    data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
    return b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + data + b"\r\n"


def stream(frames):
    return Response(frames, mimetype="multipart/x-mixed-replace; boundary=frame")


def start_job():
    job = current["job"] = uuid.uuid4().hex
    return job


def update(boxes, fps, **extra):
    status.update(fps=round(fps, 1), fire=any(b[0] == 1 for b in boxes), smoke=any(b[0] == 0 for b in boxes), **extra)


def run_video(job, src, dst, every):
    with lock:
        status.clear()
        cap = cv2.VideoCapture(str(src))
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 25
        total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        tmp = dst.with_name(dst.stem + "_partial.mp4")
        writer, boxes, times, n, finished = None, [], deque(maxlen=60), 0, False
        try:
            while current["job"] == job:
                ok, frame = cap.read()
                if not ok:
                    finished = n > 0
                    break
                frame = shrink(frame)
                is_new = n % every == 0  # frames in between reuse the last boxes
                if is_new:
                    boxes = find(frame)
                out = draw(frame, boxes)
                if writer is None:
                    # Windows H.264 encoder: fast, and plays in the browser (mp4v does not)
                    writer = cv2.VideoWriter(str(tmp), cv2.CAP_MSMF, cv2.VideoWriter_fourcc(*"H264"), src_fps, out.shape[1::-1])
                writer.write(out)
                n += 1
                times.append(time.perf_counter())
                if is_new:
                    update(boxes, speed(times), progress=min(99, int(100 * n / total)) if total > 0 else None)
                    yield jpeg(out)
        finally:
            cap.release()
            if writer is not None:
                writer.release()
            if finished:
                tmp.replace(dst)
                status.update(progress=100, done=True)
            else:
                tmp.unlink(missing_ok=True)
                status.update(done=True, error="Could not read this video" if n == 0 else "Stopped")


def run_camera(job, src):
    with lock:
        status.clear()
        cap = cv2.VideoCapture(int(src), cv2.CAP_DSHOW) if src.isdigit() else cv2.VideoCapture(src)
        latest, fresh, ended = [None], threading.Event(), threading.Event()

        def reader():  # always keep only the newest frame, so a slow CPU does not add lag
            while not ended.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                latest[0] = frame
                fresh.set()
            ended.set()
            fresh.set()

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        times = deque(maxlen=30)
        try:
            while current["job"] == job:
                if not fresh.wait(timeout=10) or ended.is_set():
                    status["error"] = "Camera not available or disconnected"
                    break
                fresh.clear()
                frame = shrink(latest[0])
                boxes = find(frame)
                times.append(time.perf_counter())
                update(boxes, speed(times))
                yield jpeg(draw(frame, boxes))
        finally:
            ended.set()
            thread.join(timeout=5)
            cap.release()
            status["done"] = True


@app.get("/")
def index():
    return send_file(HERE / "index.html", max_age=0)


@app.post("/upload")
def upload():
    f = request.files.get("video")
    ext = Path(f.filename).suffix.lower() if f else ""
    if ext not in VIDEO_EXT:
        return jsonify(error="Please choose a video file: " + ", ".join(sorted(VIDEO_EXT))), 400
    name = uuid.uuid4().hex + ext
    f.save(OUT / name)
    return jsonify(name=name)


@app.get("/video/<name>")
def video(name):
    src = OUT / name
    if not src.is_file():
        abort(404)
    return stream(run_video(start_job(), src, OUT / f"{src.stem}_pred.mp4", every_n()))


@app.get("/camera")
def camera():
    src = request.args.get("src", "0").strip()
    if not (src.isdigit() or src.startswith(("rtsp://", "http://", "https://"))):
        abort(400)
    return stream(run_camera(start_job(), src))


@app.get("/result/<stem>")
def result(stem):
    path = OUT / f"{stem}_pred.mp4"
    if not path.is_file():
        abort(404)
    return send_file(path, conditional=True)


@app.get("/status")
def get_status():
    return jsonify(dict(status, model=label(SEL)))


@app.post("/stop")
def stop():
    current["job"] = None
    with lock:  # wait until the running job has released the camera/files
        status.clear()
    return jsonify(ok=True)


if __name__ == "__main__":
    cfg = load_config()
    ap = argparse.ArgumentParser()
    add_model_args(ap, cfg)
    args = ap.parse_args()
    SEL = select(cfg, args.model, args.preset)
    MODEL, DEVICE = load(SEL, OV_DEVICE)
    find(np.zeros((720, 1280, 3), np.uint8))  # warm up, so the first video starts quickly
    app.run(host="127.0.0.1", port=5000, threaded=True)
