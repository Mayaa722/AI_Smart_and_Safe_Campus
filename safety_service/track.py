"""What the models saw during a video, so Security can watch the video with the boxes on it.

It is sent to the backend in parts while the video is checked. Positions go from 0 to 1 (part of the
picture's width and height), so they fit the video in any size.

frames   every checked frame: {"t": seconds, "boxes": [{"label", "confidence", "x1", "y1", "x2", "y2", "group"}]}
windows  every violence window: {"start", "end", "score", "people", "alarm", "off_by_fire"}
limits     the scores from which each model reports something, to show next to the scores
fire_from  when fire was reported. From then on the people boxes and the crowd count are off, and the backend
           decides about violence (a very strong score with two people close together still counts).
"""
import threading

from violence_rules import BORDERLINE, VIOLENCE

LABELS = {0: "SMOKE", 1: "FIRE"}
ALARMS = {VIOLENCE: "VIOLENCE", BORDERLINE: "POSSIBLE_VIOLENCE"}
FIRE_IS_OPEN = {"created", "updated", "upgraded_to_fire"}  # answers of the backend to a FIRE detection
COUNT_EVERY = 2  # people are found in every second checked frame; the frame after it keeps their boxes


class Track:
    def __init__(self, send, find_people=None, limits: dict | None = None):
        """send(part) gives a part to the backend. find_people(frame_bgr) -> [(x1, y1, x2, y2, in_group)]"""
        self.send_part, self.find_people = send, find_people
        self.frames, self.windows, self.fire_from, self.limits = [], [], None, limits
        self.people, self.seen = [], 0
        self.lock = threading.Lock()  # the violence windows come from another thread

    def add_frame(self, seconds: float, frame, boxes) -> None:
        height, width = frame.shape[:2]

        def box(label, confidence, x1, y1, x2, y2, group=False):
            def part(value, whole):
                return round(min(max(float(value) / whole, 0.0), 1.0), 4)
            return {"label": label, "confidence": None if confidence is None else round(float(confidence), 3),
                    "x1": part(x1, width), "y1": part(y1, height), "x2": part(x2, width), "y2": part(y2, height),
                    "group": group}

        found = [box(LABELS[c], p, *xyxy) for c, p, *xyxy in boxes]
        if self.find_people and self.fire_from is None:
            if self.seen % COUNT_EVERY == 0:
                self.people = [box("PERSON", None, x1, y1, x2, y2, bool(g))
                               for x1, y1, x2, y2, g in self.find_people(frame)]
            self.seen += 1
            found += self.people
        with self.lock:
            self.frames.append({"t": round(seconds, 3), "boxes": found})

    def add_window(self, score, state: str, off_by_fire: bool) -> None:
        window = {"start": score.start, "end": score.end, "score": round(score.calibrated, 3),
                  "people": score.people, "alarm": None if off_by_fire else ALARMS.get(state),
                  "off_by_fire": off_by_fire}
        with self.lock:
            self.windows.append(window)

    def fire_reported(self, seconds: float, answer: str | None) -> None:
        if answer in FIRE_IS_OPEN and self.fire_from is None:
            self.fire_from = seconds

    def send(self) -> None:
        with self.lock:
            part = {"frames": self.frames, "windows": self.windows, "fire_from": self.fire_from,
                    "limits": self.limits}
            self.frames, self.windows = [], []
        if part["frames"] or part["windows"]:
            self.send_part(part)
