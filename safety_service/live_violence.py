"""Violence on the live camera: the same frames as fire and smoke, the same model and rules as uploads.

One window = 16 pictures over the last 2 seconds. A new window starts every 2 seconds, in its own thread, so
the fire and smoke boxes never wait for it. When the model is still busy, the next window starts later and
takes the newest frames, so there is no growing delay.
"""
import base64
import logging
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import cv2

from track import ALARMS
from video import jpeg
from violence import NUM_FRAMES, TARGET_FPS, WINDOW_EVERY_SECONDS, draw_people
from violence_rules import Confirmation, Rules

logger = logging.getLogger("safety_service")

SPAN = (NUM_FRAMES - 1) / TARGET_FPS  # 2 seconds
BREAK_SECONDS = 1.0    # no frame for this long: what came before is another scene
PEOPLE_SECONDS = 1.5    # boxes around people stay this long. On a busy computer one search takes half a second
FEWEST_FRAMES = 12     # different frames in one window. With fewer (below 6 per second) the movement is not clear
STARTING, CHECKING, TOO_FEW_FRAMES, FAILED = "STARTING", "CHECKING", "TOO_FEW_FRAMES", "FAILED"


class SharedModel:
    """One violence model for the uploads and the live camera: one window at a time, the live camera first."""

    def __init__(self, model):
        self.model, self.free = model, threading.Condition()
        self.busy, self.live_waiting = False, 0

    def run(self, live: bool, work, *args):
        with self.free:
            self.live_waiting += live
            self.free.wait_for(lambda: not self.busy and (live or not self.live_waiting))
            self.live_waiting -= live
            self.busy = True
        try:
            return work(*args)
        finally:
            with self.free:
                self.busy = False
                self.free.notify_all()


class Turn:
    """The shared model as the uploads (live=False) or the live camera (live=True) see it."""

    def __init__(self, shared: SharedModel, live: bool):
        self.shared, self.live = shared, live

    def __getattr__(self, name):
        value = getattr(self.shared.model, name)
        if name != "score_window":  # people_in has its own lock, so the fire check does not wait for a window
            return value
        return lambda *args: self.shared.run(self.live, value, *args)


class LiveViolence:
    """Receives every live frame. now is what the browser gets with the boxes."""

    def __init__(self, camera_id: str, model, rules: Rules, send_detection, clock=time.monotonic):
        self.camera_id, self.model, self.rules, self.clock = camera_id, model, rules, clock
        self.send_detection = send_detection
        self.frames: deque = deque()  # (seconds, frame), the last 2 seconds
        self.next_window = None       # when the next window may end
        self.scene = 0                # changes when the camera paused, so an old answer is not shown
        self.confirmation = Confirmation(rules)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.running = None
        self.finder = ThreadPoolExecutor(max_workers=1)
        self.finding, self.people = None, (float("-inf"), [])  # when, and who
        self.now = {"status": STARTING}

    def add(self, frame_bgr) -> None:
        now = self.clock()
        if self.frames and now - self.frames[-1][0] > BREAK_SECONDS:
            self.frames.clear()
            self.scene += 1
            self.next_window, self.confirmation, self.now = None, Confirmation(self.rules), {"status": STARTING}
        self.frames.append((now, frame_bgr))
        if self.next_window is None:
            self.next_window = now + SPAN
        while len(self.frames) > 1 and self.frames[1][0] <= now - SPAN:
            self.frames.popleft()
        if now < self.next_window or (self.running and not self.running.done()):
            return
        self.next_window = now + WINDOW_EVERY_SECONDS
        window = self._window(now)
        if len({id(frame) for frame in window}) < FEWEST_FRAMES:
            self.confirmation, self.now = Confirmation(self.rules), {"status": TOO_FEW_FRAMES}
            return
        self.running = self.worker.submit(self._check, window, now, self.scene, self.confirmation)

    def people_on(self, frame_bgr) -> list:
        """The people on the picture while there is a violence alarm, otherwise nobody. They are searched in another
        thread, so the fire and smoke boxes never wait: the answer is the newest result."""
        if not self.now.get("alarm"):
            self.people = (float("-inf"), [])
            return []
        now = self.clock()
        if self.finding is None or self.finding.done():
            self.finding = self.finder.submit(self._find_people, frame_bgr, now)
        seconds, people = self.people
        return people if now - seconds <= PEOPLE_SECONDS else []

    def _find_people(self, frame_bgr, now: float) -> None:
        try:
            people = [{"x1": round(x1), "y1": round(y1), "x2": round(x2), "y2": round(y2), "group": bool(g)}
                      for x1, y1, x2, y2, g in self.model.people_in(frame_bgr)]
            if people:  # missed in one picture of a fight: the last boxes stay, so they do not flicker
                self.people = (now, people)
        except Exception as error:
            logger.warning("Live people boxes failed: %s", type(error).__name__)

    def _window(self, now: float) -> list:
        """The frame closest to each of the 16 moments."""
        moments = [now - SPAN + k / TARGET_FPS for k in range(NUM_FRAMES)]
        return [min(self.frames, key=lambda item: abs(item[0] - moment))[1] for moment in moments]

    def _check(self, window: list, seconds: float, scene: int, confirmation: Confirmation) -> None:
        try:
            answer = self._score(window, seconds, confirmation)
        except Exception as error:
            logger.warning("Live violence check failed: %s", type(error).__name__)
            answer = {"status": FAILED}
        if scene == self.scene:
            self.now = answer

    def _score(self, window: list, seconds: float, confirmation: Confirmation) -> dict:
        rgb = [cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame in window]
        score = self.model.score_window(rgb, {k: rgb[k] for k in self.model.full_frames})
        confirmed = confirmation.add(score.calibrated, score.people, seconds)
        alarm, off_by_fire = ALARMS.get(self.rules.state(score.calibrated, score.people, confirmed)), False
        if score.calibrated >= self.rules.floor:
            answer = self._send(score, draw_people(window[self.model.evidence], score, confirmed), confirmed)
            off_by_fire = answer == "logged_suppressed_fire_active"
        return {"status": CHECKING, "alarm": None if off_by_fire else alarm, "off_by_fire": off_by_fire,
                "score": round(score.calibrated, 3), "people": score.people}

    def _send(self, score, picture, confirmed: bool) -> str | None:
        """A problem with the backend does not stop the checks."""
        try:
            return self.send_detection({
                "source_type": "CAMERA", "camera_id": self.camera_id, "event_type": "VIOLENCE",
                "confidence": round(score.calibrated, 6), "people_count": score.people,
                "people_close": score.people_close, "confirmed": confirmed,
                "image_base64": base64.b64encode(jpeg(picture)).decode()})
        except Exception as error:
            logger.warning("Could not send a live violence detection: %s", type(error).__name__)

    def close(self) -> None:
        """Lets the window that is being checked finish, so its detection is not lost."""
        self.worker.shutdown(wait=True)
        self.finder.shutdown(wait=True)
