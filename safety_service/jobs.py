"""Processes uploaded videos one at a time and reports to the backend.

The service never writes to the database: it downloads the video from the backend,
then sends status updates and detections back to the backend's /internal routes.
"""
import base64
import logging
import queue
import tempfile
import threading
import time
from pathlib import Path

import httpx2

from track import Track
from video import VideoError, jpeg, process, shrink, write_copy
from violence_rules import Confirmation, Rules

logger = logging.getLogger("safety_service")

# The check of an uploaded video waits this long for the copy, so Security sees the video before its alert.
# Videos that browsers can play need no copy and do not wait. The live camera never comes here.
COPY_FIRST_SECONDS = 10


class Backend:
    """The backend's /internal routes, called with the service key."""

    def __init__(self, base_url: str, key: str):
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-Service-Key": key}

    def download(self, upload_id: str, target: Path) -> None:
        with httpx2.stream("GET", f"{self.base_url}/internal/uploads/{upload_id}/video",
                           headers=self.headers, timeout=60) as response:
            response.raise_for_status()
            with target.open("wb") as out:
                for chunk in response.iter_bytes():
                    out.write(chunk)

    def status(self, upload_id: str, **body) -> None:
        response = httpx2.post(f"{self.base_url}/internal/uploads/{upload_id}/status",
                               json=body, headers=self.headers, timeout=10)
        response.raise_for_status()

    def detection(self, body: dict) -> str | None:
        """Returns what the backend did with it, e.g. "created"."""
        response = httpx2.post(f"{self.base_url}/internal/detections", json=body,
                               headers=self.headers, timeout=10)
        response.raise_for_status()
        return response.json().get("result")

    def boxes(self, upload_id: str, part: dict) -> None:
        httpx2.post(f"{self.base_url}/internal/uploads/{upload_id}/boxes", json=part,
                    headers=self.headers, timeout=10).raise_for_status()

    def playable_copy(self, upload_id: str, path: Path) -> None:
        with path.open("rb") as file:
            httpx2.put(f"{self.base_url}/internal/uploads/{upload_id}/playable", content=file,
                       headers=self.headers, timeout=300).raise_for_status()


def run_job(upload_id: str, max_seconds: float, find, backend, sample_fps: float = 5,
            violence=None, rules: Rules = Rules(), limits: dict | None = None) -> dict:
    """Processes one uploaded video from start to end. Returns a short summary.
    violence is the loaded ViolenceModel, or None to check fire and smoke only.
    limits: the fire and smoke scores from which something is reported, only to show them."""
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="safety-job-") as folder:
        path, copy = Path(folder) / "video", Path(folder) / "copy.webm"

        def optional(what, *args):
            """The boxes and the copy are only for watching: a problem with them never stops the check."""
            try:
                what(upload_id, *args)
            except httpx2.HTTPError as error:
                logger.warning("Upload %s: %s was not saved (%s)", upload_id, what.__name__, type(error).__name__)

        def make_copy():
            try:
                if write_copy(path, copy, stop.is_set):
                    optional(backend.playable_copy, copy)
            except Exception:
                logger.exception("Upload %s: the copy for the browser could not be made", upload_id)

        stop, copying = threading.Event(), threading.Thread(target=make_copy, daemon=True)
        try:
            backend.download(upload_id, path)
            backend.status(upload_id, status="PROCESSING", progress_percent=0)
            copying.start()
            copying.join(COPY_FIRST_SECONDS)  # a long video: the rest of the copy is made next to the check

            shown = dict(limits or {})
            if violence:
                shown.update(violence=rules.alert, possible_violence=rules.floor)
            track = Track(lambda part: optional(backend.boxes, part), getattr(violence, "people_in", None), shown)
            scan, counted = None, {}  # people are not counted any more once there is a fire
            fire_seen, percent_sent = False, 0

            def send(event_type, confidence, image, offset, **more):
                nonlocal fire_seen
                if event_type == "FIRE" and not fire_seen:
                    fire_seen = True
                    if scan:
                        scan.wait()  # a fight before the fire is reported before it, or the fire would hide it
                answer = backend.detection({
                    "source_type": "UPLOAD", "upload_id": upload_id, "event_type": event_type,
                    "confidence": round(confidence, 6), "video_offset_seconds": offset,
                    "image_base64": base64.b64encode(image).decode(), **more})
                if event_type == "FIRE":
                    track.fire_reported(offset, answer)
                return answer

            def start_violence(fps, total, send_violence):
                nonlocal scan
                from violence import ViolenceScan, draw_people
                confirmation = Confirmation(rules)

                def on_window(score, frame):
                    if track.fire_from is None:
                        counted.update(people_count=score.people,
                                       max_people_count=max(score.people, counted.get("max_people_count", 0)))
                    confirmed = confirmation.add(score.calibrated, score.people, score.offset)
                    answer = None
                    if score.calibrated >= rules.floor:
                        answer = send_violence(score.calibrated, jpeg(shrink(draw_people(frame, score, confirmed))), score.offset,
                                               people_count=score.people, people_close=score.people_close,
                                               confirmed=confirmed)
                    track.add_window(score, rules.state(score.calibrated, score.people, confirmed),
                                     answer == "logged_suppressed_fire_active")

                scan = ViolenceScan(violence, fps, total, on_window, in_background=True)
                return scan

            def progress(percent, duration):
                nonlocal percent_sent
                track.send()
                if percent > percent_sent:
                    percent_sent = percent
                    backend.status(upload_id, status="PROCESSING", progress_percent=percent,
                                   duration_seconds=duration, **counted)

            result = process(path, find, send, progress, sample_fps=sample_fps, max_seconds=max_seconds,
                             start_violence=start_violence if violence else None,
                             on_frame=track.add_frame)
            track.send()
            copying.join()  # the backend takes the copy only until the video is DONE
            people = {k: v for k, v in counted.items() if k == "max_people_count"}
            backend.status(upload_id, status="DONE", duration_seconds=result.duration_seconds, **people)
            outcome = {"status": "DONE", "result": result}
        except VideoError as error:
            _report_failure(backend, upload_id, str(error))
            outcome = {"status": "FAILED", "reason": str(error)}
        except Exception as error:
            logger.exception("Processing upload %s failed", upload_id)
            reason = ("Could not reach the backend" if isinstance(error, httpx2.HTTPError)
                      else "The video could not be processed")
            _report_failure(backend, upload_id, reason)
            outcome = {"status": "FAILED", "reason": reason}
        finally:
            stop.set()
            if copying.ident:
                copying.join()  # it still uses the files of this folder
    outcome["seconds"] = round(time.perf_counter() - started, 2)
    return outcome


def _report_failure(backend, upload_id: str, reason: str) -> None:
    try:
        backend.status(upload_id, status="FAILED", failure_reason=reason)
    except Exception:
        logger.warning("Could not report the failure of upload %s to the backend", upload_id)


class Worker:
    """One background thread, one video at a time (the model is not shared between threads)."""

    def __init__(self, find, backend, sample_fps: float, violence=None, rules: Rules = Rules(),
                 limits: dict | None = None):
        self.find, self.backend, self.sample_fps = find, backend, sample_fps
        self.violence, self.rules, self.limits = violence, rules, limits
        self.queue: queue.Queue = queue.Queue()
        self.busy = False
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def add(self, upload_id: str, max_seconds: float) -> None:
        self.queue.put((upload_id, max_seconds))

    def waiting(self) -> int:
        return self.queue.qsize() + (1 if self.busy else 0)

    def _loop(self) -> None:
        while True:
            upload_id, max_seconds = self.queue.get()
            self.busy = True
            try:
                outcome = run_job(upload_id, max_seconds, self.find, self.backend, self.sample_fps,
                                  self.violence, self.rules, self.limits)
                result = outcome.get("result")
                details = (f"{result.frames_checked} frames checked, {result.violence_windows} violence windows, "
                           f"most people {result.max_people}, best {result.best or 'none'}, "
                           f"{result.detections_sent} detections sent" if result else outcome.get("reason"))
                logger.info("Upload %s: %s in %ss (%s)", upload_id, outcome["status"], outcome["seconds"], details)
            finally:
                self.busy = False
                self.queue.task_done()
