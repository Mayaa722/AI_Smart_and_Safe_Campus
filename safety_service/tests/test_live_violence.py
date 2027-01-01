"""Violence on the live camera with a fake model and a clock the test moves: windows every 2 seconds from the
same frames as fire and smoke, the upload rules, too few frames, pauses, and sharing the model with uploads."""
import base64
import threading
import uuid

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

import main
from config import settings
from live import LiveCamera
from live_violence import LiveViolence, SharedModel, Turn
from violence import Score
from violence_rules import Rules

KEY = {"X-Service-Key": "test-service-key"}
CAMERA = str(uuid.uuid4())


class FakeModel:
    """Gives the k-th window the k-th score (the last one repeats), and remembers the frames it received."""
    full_frames, evidence = (0, 5, 9, 10, 15), 10

    def __init__(self, *scores, people=2, close=False):
        self.scores, self.people, self.close, self.windows = scores or (0.1,), people, close, []

    def people_in(self, frame):
        return [(5.4, 5, 20, 40, False)]

    def score_window(self, frames, full):
        self.windows.append((frames, full))
        score = self.scores[min(len(self.windows), len(self.scores)) - 1]
        if isinstance(score, Exception):
            raise score
        return Score(0.5, score, self.people, self.people, [[5, 5, 20, 40]], people_close=self.close)


class Scene:
    """A live camera at 8 frames per second. The red value of each picture is its number."""

    def __init__(self, model, answer="created"):
        self.time, self.count, self.sent, self.answer = 100.0, 0, [], answer
        self.violence = LiveViolence(CAMERA, model, Rules(), self.send, clock=lambda: self.time)

    def send(self, body):
        self.sent.append(body)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def film(self, seconds, fps=8):
        """Returns what the browser sees after the last frame."""
        for _ in range(round(seconds * fps)):
            self.violence.add(np.full((48, 64, 3), (0, 0, self.count % 256), np.uint8))
            if self.violence.running:
                self.violence.running.result(5)
            self.count += 1
            self.time += 1 / fps
        return self.violence.now


def test_a_window_covers_the_last_two_seconds_and_a_new_one_comes_every_two_seconds():
    model = FakeModel(0.1)
    scene = Scene(model)
    assert scene.film(2) == {"status": "STARTING"} and model.windows == []
    assert scene.film(0.125) == {"status": "CHECKING", "alarm": None, "off_by_fire": False, "score": 0.1, "people": 2}
    frames, full = model.windows[0]
    numbers = [int(f[0, 0, 0]) for f in frames]  # RGB: the red value comes first
    assert len(frames) == 16 and numbers[0] == 0 and numbers[-1] == 16 and numbers == sorted(set(numbers))
    assert set(full) == set(model.full_frames)
    scene.film(6)
    assert len(model.windows) == 4 and scene.sent == []  # a low score is not sent


def test_the_second_window_in_a_row_confirms_violence():
    scene = Scene(FakeModel(0.7, 0.7))
    assert scene.film(2.125)["alarm"] == "POSSIBLE_VIOLENCE"
    assert scene.film(2)["alarm"] == "VIOLENCE"
    assert [(d["event_type"], d["confidence"], d["confirmed"]) for d in scene.sent] == [
        ("VIOLENCE", 0.7, False), ("VIOLENCE", 0.7, True)]


def test_a_very_high_score_is_violence_at_once_with_evidence():
    scene = Scene(FakeModel(0.9, close=True))
    assert scene.film(2.125)["alarm"] == "VIOLENCE"
    [sent] = scene.sent
    assert sent["source_type"] == "CAMERA" and sent["camera_id"] == CAMERA and "video_offset_seconds" not in sent
    assert (sent["people_count"], sent["people_close"], sent["confirmed"]) == (2, True, True)
    assert base64.b64decode(sent["image_base64"]).startswith(b"\xff\xd8\xff")


@pytest.mark.parametrize("score, people, alarm", [
    (0.52, 2, None), (0.53, 2, "POSSIBLE_VIOLENCE"), (0.74, 1, None), (0.75, 1, "POSSIBLE_VIOLENCE"),
    (0.84, 0, None), (0.85, 0, "VIOLENCE")])
def test_the_people_rules_of_uploads(score, people, alarm):
    assert Scene(FakeModel(score, people=people)).film(2.125)["alarm"] == alarm


def test_people_get_boxes_only_during_violence():
    scene = Scene(FakeModel(0.9, 0.1))
    frame = np.zeros((48, 64, 3), np.uint8)

    def people():
        scene.violence.people_on(frame)
        if scene.violence.finding:
            scene.violence.finding.result(5)
        return scene.violence.people_on(frame)

    assert people() == [] and scene.violence.finding is None  # nobody is searched without an alarm
    scene.film(2.125)
    assert people() == [{"x1": 5, "y1": 5, "x2": 20, "y2": 40, "group": False}]
    assert scene.film(2)["alarm"] is None and people() == []


def test_violence_during_a_fire_is_not_shown_as_an_alarm():
    now = Scene(FakeModel(0.7), answer="logged_suppressed_fire_active").film(2.125)
    assert now["alarm"] is None and now["off_by_fire"] is True


def test_a_backend_problem_does_not_stop_the_checks():
    scene = Scene(FakeModel(0.9), answer=ConnectionError("backend down"))
    assert scene.film(4.125)["alarm"] == "VIOLENCE" and len(scene.sent) == 2


def test_a_model_problem_is_shown_and_the_next_window_is_checked():
    scene = Scene(FakeModel(RuntimeError("model"), 0.1))
    assert scene.film(2.125) == {"status": "FAILED"}
    assert scene.film(2)["status"] == "CHECKING"


def test_too_few_frames_are_not_guessed():
    model = FakeModel(0.9)
    assert Scene(model).film(4, fps=4) == {"status": "TOO_FEW_FRAMES"} and model.windows == []


def test_after_a_pause_everything_starts_again():
    model = FakeModel(0.6)
    scene = Scene(model)
    scene.film(2.125)
    scene.time += 5
    assert scene.film(1) == {"status": "STARTING"}
    # The window before the pause does not confirm this one, and none of its frames is used.
    assert scene.film(1.125)["alarm"] == "POSSIBLE_VIOLENCE"
    assert min(int(f[0, 0, 0]) for f in model.windows[-1][0]) >= 17


def test_a_slow_model_never_holds_the_frames_and_gets_the_newest_ones():
    go, model = threading.Event(), FakeModel(0.1)
    quick = model.score_window
    model.score_window = lambda *a: (go.wait(5), quick(*a))[1]
    scene = Scene(model)

    def film(frames):
        for _ in range(frames):
            scene.violence.add(np.full((48, 64, 3), (0, 0, scene.count), np.uint8))
            scene.count += 1
            scene.time += 1 / 8

    film(17 + 40)  # five more seconds while the first window is still being checked
    assert scene.violence.now == {"status": "STARTING"}
    go.set()
    scene.violence.running.result(5)
    film(1)
    scene.violence.close()
    assert len(model.windows) == 2 and int(model.windows[1][0][-1][0, 0, 0]) == 57


# ---------- one model for uploads and the live camera ----------

def test_the_live_camera_goes_before_a_waiting_upload_and_never_together():
    order, inside, together = [], [], []

    class Model:
        evidence = 10

        def score_window(self, name, _=None):
            inside.append(name)
            together.append(len(inside))
            if name == "first":
                started.set()
                go.wait(5)
            order.append(name)
            inside.remove(name)

    started, go, shared = threading.Event(), threading.Event(), SharedModel(Model())
    upload, live = Turn(shared, live=False), Turn(shared, live=True)
    threads = [threading.Thread(target=upload.score_window, args=("first",))]
    threads[0].start()
    started.wait(5)
    for turn, name in [(upload, "upload"), (live, "live")]:
        threads.append(threading.Thread(target=turn.score_window, args=(name,)))
        threads[-1].start()
        threading.Event().wait(0.05)
    go.set()
    [t.join(5) for t in threads]
    assert order == ["first", "live", "upload"] and max(together) == 1
    assert upload.evidence == 10 and getattr(upload, "people_in", None) is None


def test_an_error_gives_the_model_back():
    shared = SharedModel(FakeModel(RuntimeError("model"), 0.1))
    with pytest.raises(RuntimeError):
        Turn(shared, live=True).score_window([], {})
    assert Turn(shared, live=False).score_window([], {}).calibrated == 0.1


# ---------- together with fire and smoke ----------

def test_both_models_get_the_same_frames():
    seen, given = [], []
    violence = LiveViolence(CAMERA, FakeModel(), Rules(), lambda d: None)
    add = violence.add
    violence.add = lambda f: (given.append(f), add(f))
    camera = LiveCamera(CAMERA, lambda f: seen.append(f) or [], lambda d: None, violence=violence)
    answer = camera.check(cv2.imencode(".jpg", np.full((48, 64, 3), 90, np.uint8))[1].tobytes())
    camera.close()
    assert answer["violence"] == {"status": "STARTING"} and answer["boxes"] == []
    assert seen[0] is given[0]


def test_the_live_socket_uses_the_violence_model(monkeypatch):
    monkeypatch.setattr(settings, "safety_service_key", KEY["X-Service-Key"])
    monkeypatch.setattr(main.app.state, "find", lambda f: [], raising=False)
    monkeypatch.setattr(main.app.state, "violence", FakeModel(), raising=False)
    with TestClient(main.app) as client, client.websocket_connect(f"/live/{CAMERA}", headers=KEY) as socket:
        socket.send_bytes(cv2.imencode(".jpg", np.zeros((48, 64, 3), np.uint8))[1].tobytes())
        assert socket.receive_json()["violence"] == {"status": "STARTING"}
