"""Live camera frames: one JPEG in, the boxes out, and detections to the backend.

At most ONE detection per class (fire, smoke) per second is sent: the first one at once,
then the best frame of each following second. Violence is checked on the same frames (live_violence.py).
"""
import base64
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from fire_smoke import NAMES
from video import EVENT_TYPES, draw, jpeg, shrink

logger = logging.getLogger("safety_service")
SECONDS_BETWEEN = 1.0


class LiveCamera:
    def __init__(self, camera_id: str, find, send_detection, clock=time.monotonic, violence=None):
        self.camera_id, self.find, self.send_detection, self.clock = camera_id, find, send_detection, clock
        self.last_sent: dict[int, float] = {}
        self.waiting: dict[int, tuple] = {}  # class -> (confidence, frame, boxes), best not sent yet
        self.violence = violence              # LiveViolence, or None to check fire and smoke only
        self.sender = ThreadPoolExecutor(max_workers=1)  # a slow backend never delays the boxes

    def check(self, data: bytes) -> dict:
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
        if frame is None:
            return {"error": "This frame could not be read"}
        frame = shrink(frame)
        if self.violence:
            self.violence.add(frame)
        started = time.perf_counter()
        boxes = self.find(frame)
        model_ms = round((time.perf_counter() - started) * 1000)
        self._collect(frame, boxes)
        height, width = frame.shape[:2]
        more = {"violence": self.violence.now, "people": self.violence.people_on(frame)} if self.violence else {}
        return {"width": width, "height": height, "model_ms": model_ms, **more,
                "boxes": [{"label": NAMES[c], "confidence": round(p, 3), "x1": x1, "y1": y1, "x2": x2, "y2": y2}
                          for c, p, x1, y1, x2, y2 in boxes]}

    def _collect(self, frame, boxes) -> None:
        for c in EVENT_TYPES:
            confidence = max((b[1] for b in boxes if b[0] == c), default=None)
            if confidence is not None and (c not in self.waiting or confidence > self.waiting[c][0]):
                self.waiting[c] = (confidence, frame, boxes)
        for c in sorted(self.waiting):  # smoke before fire
            if c not in self.last_sent or self.clock() - self.last_sent[c] >= SECONDS_BETWEEN:
                self._send(c)

    def _send(self, c: int) -> None:
        confidence, frame, boxes = self.waiting.pop(c)
        self.last_sent[c] = self.clock()
        self.sender.submit(self._deliver, EVENT_TYPES[c], confidence, frame, boxes)

    def _deliver(self, event_type, confidence, frame, boxes) -> None:
        try:
            self.send_detection({"source_type": "CAMERA", "camera_id": self.camera_id, "event_type": event_type,
                                 "confidence": round(confidence, 4),
                                 "image_base64": base64.b64encode(jpeg(draw(frame, boxes))).decode()})
        except Exception as error:
            logger.warning("Could not send a live detection: %s", type(error).__name__)

    def close(self) -> None:
        """Sends what is still waiting, then stops."""
        for c in sorted(self.waiting):
            self._send(c)
        self.sender.shutdown(wait=True)
        if self.violence:
            self.violence.close()
