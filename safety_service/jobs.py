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

from video import VideoError, jpeg, process, shrink
from violence_rules import Confirmation, Rules

logger = logging.getLogger("safety_service")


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

    def detection(self, body: dict) -> None:
        response = httpx2.post(f"{self.base_url}/internal/detections", json=body,
                               headers=self.headers, timeout=10)
        response.raise_for_status()


def run_job(upload_id: str, max_seconds: float, find, backend, sample_fps: float = 5,
            violence=None, rules: Rules = Rules()) -> dict:
    """Processes one uploaded video from start to end. Returns a short summary.
    violence is the loaded ViolenceModel, or None to check fire and smoke only."""
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="safety-job-") as folder:
        path = Path(folder) / "video"
        try:
            backend.download(upload_id, path)
            backend.status(upload_id, status="PROCESSING", progress_percent=0)

            def send(event_type, confidence, image, offset, **more):
                backend.detection({
                    "source_type": "UPLOAD", "upload_id": upload_id, "event_type": event_type,
                    "confidence": round(confidence, 6), "video_offset_seconds": offset,
                    "image_base64": base64.b64encode(image).decode(), **more})

            scan = None

            def start_violence(fps, total, send_violence):
                nonlocal scan
                from violence import ViolenceScan, draw_people
                confirmation = Confirmation(rules)

                def on_window(score, frame):
                    confirmed = confirmation.add(score.calibrated, score.people, score.offset)
                    if score.calibrated >= rules.floor:
                        send_violence(score.calibrated, jpeg(shrink(draw_people(frame, score))), score.offset,
                                      people_count=score.people, people_close=score.people_close,
                                      confirmed=confirmed)

                scan = ViolenceScan(violence, fps, total, on_window)
                return scan

            def progress(percent, duration):
                people = {"people_count": scan.people_now, "max_people_count": scan.max_people} if scan else {}
                backend.status(upload_id, status="PROCESSING", progress_percent=percent,
                               duration_seconds=duration, **people)

            result = process(path, find, send, progress, sample_fps=sample_fps, max_seconds=max_seconds,
                             start_violence=start_violence if violence else None)
            people = {} if result.max_people is None else {"max_people_count": result.max_people}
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
    outcome["seconds"] = round(time.perf_counter() - started, 2)
    return outcome


def _report_failure(backend, upload_id: str, reason: str) -> None:
    try:
        backend.status(upload_id, status="FAILED", failure_reason=reason)
    except Exception:
        logger.warning("Could not report the failure of upload %s to the backend", upload_id)


class Worker:
    """One background thread, one video at a time (the model is not shared between threads)."""

    def __init__(self, find, backend, sample_fps: float, violence=None, rules: Rules = Rules()):
        self.find, self.backend, self.sample_fps = find, backend, sample_fps
        self.violence, self.rules = violence, rules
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
                                  self.violence, self.rules)
                result = outcome.get("result")
                details = (f"{result.frames_checked} frames checked, {result.violence_windows} violence windows, "
                           f"most people {result.max_people}, best {result.best or 'none'}, "
                           f"{result.detections_sent} detections sent" if result else outcome.get("reason"))
                logger.info("Upload %s: %s in %ss (%s)", upload_id, outcome["status"], outcome["seconds"], details)
            finally:
                self.busy = False
                self.queue.task_done()
