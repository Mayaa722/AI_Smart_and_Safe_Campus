"""Reads an uploaded video, checks a few frames per second, and reports detections.

- Frames are checked SAMPLE_FPS times per second of video (default 5).
- Big frames are shrunk to 1280 px, as in the Flask demo, before detection.
- For each class (smoke, fire) at most ONE detection is sent per second of video:
  the frame with the highest confidence in that second, with its boxes drawn, as evidence.
- Violence is checked in the same pass, one 2-second window at a time (violence.py).
"""
from dataclasses import dataclass, field

import cv2

from fire_smoke import NAMES

MAX_SIDE = 1280  # same as the Flask demo
EVENT_TYPES = {0: "SMOKE", 1: "FIRE"}
COLORS = {0: (255, 170, 40), 1: (0, 0, 255)}  # same as the demo
EVIDENCE_MAX_BYTES = 2_000_000  # the backend refuses bigger images


class VideoError(Exception):
    """A problem with the video itself; the message is shown to Security."""


@dataclass
class Result:
    duration_seconds: float | None = None
    frames_read: int = 0
    frames_checked: int = 0
    detections_sent: int = 0
    best: dict = field(default_factory=dict)          # "FIRE"/"SMOKE" -> highest confidence
    seconds_with: dict = field(default_factory=dict)  # "FIRE"/"SMOKE" -> seconds of video with it
    smoke_confidences: list = field(default_factory=list)  # best smoke confidence of each second
    violence_windows: int = 0
    max_people: int | None = None             # None when people were not counted


def shrink(frame):
    """Copied from the Flask demo (app.py)."""
    s = MAX_SIDE / max(frame.shape[:2])
    return cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else frame


def draw(frame, boxes):
    """Boxes and labels on a copy of the frame (same look as the Flask demo)."""
    out = frame.copy()
    s = max(out.shape[:2]) / 1000
    line, font, size = max(2, round(3 * s)), cv2.FONT_HERSHEY_SIMPLEX, max(0.45, 0.7 * s)
    for c, p, x1, y1, x2, y2 in boxes:
        text = f"{NAMES[c]} {p:.0%}"
        (w, h), _ = cv2.getTextSize(text, font, size, 1)
        top = max(y1 - h - 10, 0)
        cv2.rectangle(out, (x1, y1), (x2, y2), COLORS[c], line)
        cv2.rectangle(out, (x1, top), (x1 + w + 10, top + h + 10), COLORS[c], -1)
        cv2.putText(out, text, (x1 + 5, top + h + 4), font, size, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def jpeg(frame) -> bytes:
    for quality in (85, 70, 50):
        data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
        if len(data) <= EVIDENCE_MAX_BYTES:
            return data
    return data


def process(path, find, send, progress=lambda percent, duration: None,
            sample_fps: float = 5, max_seconds: float = 600, start_violence=None) -> Result:
    """find(frame) -> boxes; send(event_type, confidence, jpeg_bytes, offset_seconds);
    progress(percent, duration_seconds). Raises VideoError for a bad or too long video.
    start_violence(fps, total_frames, send) -> ViolenceScan, or None to skip violence."""
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise VideoError("Could not read this video")
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 0 or fps > 1000:
            fps = 25  # same fallback as the demo
        total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        result = Result(duration_seconds=round(total / fps, 2) if total > 0 else None)
        too_long = f"Video is longer than {max_seconds / 60:g} minutes"
        if result.duration_seconds and result.duration_seconds > max_seconds:
            raise VideoError(too_long)

        step = max(fps / sample_fps, 1.0)
        next_sample, second, last_percent = 0.0, 0, -1
        best_in_second: dict[int, tuple] = {}  # class -> (confidence, frame, boxes, offset)

        def flush():
            for c in sorted(best_in_second):  # smoke before fire
                confidence, frame, boxes, offset = best_in_second[c]
                event = EVENT_TYPES[c]
                send(event, confidence, jpeg(draw(frame, boxes)), offset)
                result.detections_sent += 1
                result.best[event] = max(result.best.get(event, 0), confidence)
                result.seconds_with[event] = result.seconds_with.get(event, 0) + 1
                if event == "SMOKE":
                    result.smoke_confidences.append(round(confidence, 3))
            best_in_second.clear()

        def send_violence(confidence, image, offset, people):
            send("VIOLENCE", confidence, image, offset, people_count=people)
            result.detections_sent += 1
            result.best["VIOLENCE"] = max(result.best.get("VIOLENCE", 0), confidence)

        scan = start_violence(fps, int(total), send_violence) if start_violence else None

        while True:
            ok, frame = cap.read()
            if not ok:
                break
            n = result.frames_read
            result.frames_read += 1
            if n / fps > max_seconds:
                raise VideoError(too_long)
            if scan:
                scan.add(n, frame)
            if n < next_sample:
                continue
            next_sample += step
            offset = n / fps
            if int(offset) != second:
                flush()
                second = int(offset)
            frame = shrink(frame)
            boxes = find(frame)
            result.frames_checked += 1
            for c in EVENT_TYPES:
                mine = [b for b in boxes if b[0] == c]
                if mine:
                    confidence = max(b[1] for b in mine)
                    if c not in best_in_second or confidence > best_in_second[c][0]:
                        best_in_second[c] = (confidence, frame, boxes, round(offset, 2))
            if total > 0:
                percent = min(99, int(100 * n / total))
                if percent >= last_percent + 5:
                    last_percent = percent
                    progress(percent, result.duration_seconds)
        flush()
        if scan:
            scan.finish()
            result.violence_windows, result.max_people = scan.scored, scan.max_people
        if result.frames_read == 0:
            raise VideoError("Could not read this video")
        if result.duration_seconds is None:
            result.duration_seconds = round(result.frames_read / fps, 2)
        return result
    finally:
        cap.release()
