"""Reads an uploaded video, checks a few frames per second, and reports detections.

- Frames are checked SAMPLE_FPS times per second of video (default 5).
- Big frames are shrunk to 1280 px, as in the Flask demo, before detection.
- For each class (smoke, fire) at most ONE detection is sent per second of video:
  the frame with the highest confidence in that second, with its boxes drawn, as evidence.
- Violence is checked in the same pass, one 2-second window at a time (violence.py), in its own thread, so
  fire and smoke do not wait for it.
- Every checked frame also goes to on_frame, for the boxes Security sees on the playing video (track.py).
- A video that browsers cannot play (AVI, MKV, unusual codecs) is copied to WebM first, in its own thread. The
  check starts when the copy is there, or after a few seconds when the video is long (jobs.py).
"""
import time
from dataclasses import dataclass, field

import cv2

from fire_smoke import NAMES

MAX_SIDE = 1280  # same as the Flask demo
COPY_MAX_SIDE, COPY_FPS = 640, 15  # a light copy is ready in seconds and does not slow the models down
EVENT_TYPES = {0: "SMOKE", 1: "FIRE"}
COLORS = {0: (255, 170, 40), 1: (0, 0, 255)}  # same as the demo
EVIDENCE_MAX_BYTES = 2_000_000  # the backend refuses bigger images
REPORT_SECONDS = 1.0  # Security follows the check on the playing video, so it is reported this often


class VideoError(Exception):
    """A problem with the video itself; the message is shown to Security."""


@dataclass
class Result:
    duration_seconds: float | None = None
    frames_read: int = 0
    frames_checked: int = 0
    detections_sent: int = 0
    violence_sent: int = 0  # part of detections_sent
    best: dict = field(default_factory=dict)          # "FIRE"/"SMOKE" -> highest confidence
    seconds_with: dict = field(default_factory=dict)  # "FIRE"/"SMOKE" -> seconds of video with it
    smoke_confidences: list = field(default_factory=list)  # best smoke confidence of each second
    violence_windows: int = 0
    max_people: int | None = None             # None when people were not counted


def shrink(frame, side=MAX_SIDE):
    """Copied from the Flask demo (app.py)."""
    s = side / max(frame.shape[:2])
    return cv2.resize(frame, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else frame


def draw(frame, boxes):
    """Boxes and labels on a copy of the frame (same look as the Flask demo)."""
    out = frame.copy()
    s = max(out.shape[:2]) / 1000
    line = max(2, round(3 * s))
    for c, p, x1, y1, x2, y2 in boxes:
        cv2.rectangle(out, (x1, y1), (x2, y2), COLORS[c], line)
    draw_names(out, [(f"{NAMES[c]} {p:.0%}", x1, y1, COLORS[c]) for c, p, x1, y1, x2, y2 in boxes])
    return out


def draw_names(picture, names) -> None:
    """Writes (text, x, y, color) above the corner x, y of each box. A name that would cover another one goes lower,
    and is left out when there is no room, so the names around it stay readable."""
    s = max(picture.shape[:2]) / 1000
    font, size, taken = cv2.FONT_HERSHEY_SIMPLEX, max(0.45, 0.7 * s), []
    for text, x, y, color in names:
        (w, h), _ = cv2.getTextSize(text, font, size, 1)
        w, h = w + 10, h + 10
        left = max(0, min(int(x), picture.shape[1] - w))
        first = max(int(y) - h, 0)
        places = [first + k * h for k in range(8) if first + (k + 1) * h <= picture.shape[0]]
        top = next((t for t in places if all(left >= x2 or x1 >= left + w or abs(t - y1) >= h for x1, x2, y1 in taken)),
                   None)
        if top is None:
            continue
        taken.append((left, left + w, top))
        cv2.rectangle(picture, (left, top), (left + w, top + h), color, -1)
        cv2.putText(picture, text, (left + 5, top + h - 6), font, size, (255, 255, 255), 1, cv2.LINE_AA)


def jpeg(frame) -> bytes:
    for quality in (85, 70, 50):
        data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
        if len(data) <= EVIDENCE_MAX_BYTES:
            return data
    return data


def browser_can_play(path, cap) -> bool:
    """MP4 or MOV with H.264, AV1 or VP9 inside (Chrome, Edge and Firefox)."""
    with open(path, "rb") as file:
        mp4 = file.read(12)[4:8] == b"ftyp"
    codec = int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little", signed=False).lower()
    return mp4 and codec in (b"avc1", b"h264", b"avc3", b"x264", b"av01", b"vp09", b"vp90")


def frames_per_second(cap) -> float:
    fps = cap.get(cv2.CAP_PROP_FPS)
    return fps if fps and 0 < fps <= 1000 else 25  # same fallback as the demo


def write_copy(path, target, stop=lambda: False) -> bool:
    """A light WebM copy with a fixed number of frames per second, only when browsers cannot play the video.
    It is only for watching: the models always check the original. Returns True when there is a complete copy. stop() is asked before every frame."""
    cap, copy = cv2.VideoCapture(str(path)), None
    try:
        if not cap.isOpened() or browser_can_play(path, cap):
            return False
        fps, n = frames_per_second(cap), 0
        every = max(1, round(fps / COPY_FPS))  # 30 frames per second become 15
        while cap.grab():
            if stop():
                return False
            n += 1
            if (n - 1) % every:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                break
            small = shrink(frame, COPY_MAX_SIDE)
            if copy is None:
                copy = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"VP80"), fps / every,
                                       (small.shape[1], small.shape[0]))
            copy.write(small)
        return copy is not None
    finally:
        cap.release()
        if copy is not None:
            copy.release()


def process(path, find, send, progress=lambda percent, duration: None,
            sample_fps: float = 5, max_seconds: float = 600, start_violence=None,
            on_frame=None) -> Result:
    """find(frame) -> boxes; send(event_type, confidence, jpeg_bytes, offset_seconds);
    progress(percent, duration_seconds), every 5% and every second. Raises VideoError for a bad or too long video.
    start_violence(fps, total_frames, send) -> ViolenceScan, or None to skip violence.
    on_frame(seconds, frame, boxes) is called for every checked frame."""
    cap, scan = cv2.VideoCapture(str(path)), None
    try:
        if not cap.isOpened():
            raise VideoError("Could not read this video")
        fps = frames_per_second(cap)
        total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        result = Result(duration_seconds=round(total / fps, 2) if total > 0 else None)
        too_long = f"Video is longer than {max_seconds / 60:g} minutes"
        if result.duration_seconds and result.duration_seconds > max_seconds:
            raise VideoError(too_long)

        step = max(fps / sample_fps, 1.0)
        next_sample, second, last_percent, last_report = 0.0, 0, -1, time.monotonic()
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

        def send_violence(confidence, image, offset, **more):
            answer = send("VIOLENCE", confidence, image, offset, **more)
            result.violence_sent += 1
            result.best["VIOLENCE"] = max(result.best.get("VIOLENCE", 0), confidence)
            return answer

        scan = start_violence(fps, int(total), send_violence) if start_violence else None

        copied = not browser_can_play(path, cap)  # Security watches the copy, see write_copy

        while True:
            ok, frame = cap.read()
            if not ok:
                break
            n = result.frames_read
            result.frames_read += 1
            if n / fps > max_seconds:
                raise VideoError(too_long)
            if int(n / fps) != second:  # before the violence window, so a fire in it is already reported
                flush()
                second = int(n / fps)
            # The browser shows a frame at its own time. The copy has a fixed number of frames per second.
            shown_at = 0 if copied else cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if scan:
                scan.add(n, frame)
            if n < next_sample:
                continue
            next_sample += step
            offset = n / fps
            frame = shrink(frame)
            boxes = find(frame)
            result.frames_checked += 1
            if on_frame:
                on_frame(shown_at if shown_at > 0 else offset, frame, boxes)
            for c in EVENT_TYPES:
                mine = [b for b in boxes if b[0] == c]
                if mine:
                    confidence = max(b[1] for b in mine)
                    if c not in best_in_second or confidence > best_in_second[c][0]:
                        best_in_second[c] = (confidence, frame, boxes, round(offset, 2))
            if total > 0:
                percent = min(99, int(100 * n / total))
                if percent >= last_percent + 5 or time.monotonic() - last_report >= REPORT_SECONDS:
                    last_percent, last_report = percent, time.monotonic()
                    progress(percent, result.duration_seconds)
        flush()
        if scan:
            scan.finish()
            result.detections_sent += result.violence_sent
            result.violence_windows, result.max_people = scan.scored, scan.max_people
        if result.frames_read == 0:
            raise VideoError("Could not read this video")
        if result.duration_seconds is None:
            result.duration_seconds = round(result.frames_read / fps, 2)
        return result
    finally:
        if scan:
            scan.close()
        cap.release()
