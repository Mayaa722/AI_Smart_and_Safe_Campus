"""Safety AI service with a fake model and a fake backend: frame sampling, one detection per
class per second, thresholds per class, progress, too long or broken videos, and the /jobs route."""
import threading
import time
import uuid
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

import fire_smoke
import jobs
import main
import video
from config import settings

KEY = "test-service-key"


def make_video(path, seconds: float, fps: int = 25, size=(320, 240)):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    for n in range(int(seconds * fps)):
        frame = np.full((size[1], size[0], 3), n % 255, dtype=np.uint8)
        writer.write(frame)
    writer.release()
    return path


class FakeModel:
    """Returns boxes chosen by the test for the k-th checked frame."""

    def __init__(self, boxes_for=lambda k: []):
        self.boxes_for, self.calls = boxes_for, 0

    def find(self, frame):
        boxes = self.boxes_for(self.calls)
        self.calls += 1
        return boxes


def fire(p):
    return (1, p, 10, 10, 60, 60)


def smoke(p):
    return (0, p, 20, 20, 80, 80)


class Recorder:
    def __init__(self):
        self.sent, self.progress = [], []

    def send(self, event_type, confidence, image, offset):
        self.sent.append((event_type, confidence, image, offset))

    def report(self, percent, duration):
        self.progress.append(percent)


# ---------- sampling ----------

def test_checks_five_frames_per_second(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=4, fps=25)
    model, rec = FakeModel(), Recorder()
    result = video.process(clip, model.find, rec.send, sample_fps=5)
    assert result.frames_read == 100 and model.calls == 20 and result.frames_checked == 20
    assert result.duration_seconds == 4.0 and rec.sent == []


def test_sampling_works_when_fps_is_not_a_multiple(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=3, fps=12)
    model = FakeModel()
    video.process(clip, model.find, Recorder().send, sample_fps=5)
    assert model.calls == 15


def test_short_low_fps_video_checks_every_frame(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=2, fps=3)
    model = FakeModel()
    video.process(clip, model.find, Recorder().send, sample_fps=5)
    assert model.calls == 6


# ---------- one detection per class per second ----------

def test_one_detection_per_second_with_the_best_frame(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=3, fps=25)
    confidences = [0.3, 0.9, 0.5, 0.4, 0.2, 0.6, 0.7, 0.8, 0.61, 0.62, 0.5, 0.5, 0.5, 0.95, 0.5]
    model, rec = FakeModel(lambda k: [fire(confidences[k])]), Recorder()
    result = video.process(clip, model.find, rec.send, sample_fps=5)
    assert [(e, c) for e, c, _, _ in rec.sent] == [("FIRE", 0.9), ("FIRE", 0.8), ("FIRE", 0.95)]
    # time in the video of the best frame: checked frame k is frame 5k at 25 fps
    assert [o for _, _, _, o in rec.sent] == [0.2, 1.4, 2.6]
    assert result.best == {"FIRE": 0.95} and result.seconds_with == {"FIRE": 3}


def test_smoke_and_fire_in_the_same_second_are_both_sent_smoke_first(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=1, fps=25)
    model, rec = FakeModel(lambda k: [fire(0.5), smoke(0.6), smoke(0.4)]), Recorder()
    result = video.process(clip, model.find, rec.send, sample_fps=5)
    assert [(e, c) for e, c, _, _ in rec.sent] == [("SMOKE", 0.6), ("FIRE", 0.5)]
    assert result.smoke_confidences == [0.6]


def test_seconds_without_detection_send_nothing(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=3, fps=25)
    model, rec = FakeModel(lambda k: [fire(0.7)] if 5 <= k < 10 else []), Recorder()
    video.process(clip, model.find, rec.send, sample_fps=5)
    assert [o for _, _, _, o in rec.sent] == [1.0]


def test_evidence_is_a_jpeg_under_the_backend_limit(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=1, fps=25, size=(1920, 1080))
    model, rec = FakeModel(lambda k: [fire(0.7)]), Recorder()
    video.process(clip, model.find, rec.send, sample_fps=5)
    image = rec.sent[0][2]
    assert image.startswith(b"\xff\xd8\xff") and len(image) <= video.EVIDENCE_MAX_BYTES
    decoded = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
    assert max(decoded.shape[:2]) == video.MAX_SIDE  # shrunk like the demo


# ---------- progress, bad videos ----------

def test_progress_goes_up_and_stays_below_100(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=4, fps=25)
    rec = Recorder()
    video.process(clip, FakeModel().find, rec.send, rec.report, sample_fps=5)
    # 0% is sent by the job itself when it starts (see test_job_reports_processing_detections_then_done)
    assert rec.progress == sorted(rec.progress) and rec.progress[0] == 5 and max(rec.progress) <= 99
    assert len(rec.progress) >= 5


def test_too_long_video_is_refused_before_checking_frames(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=3, fps=25)
    model = FakeModel()
    with pytest.raises(video.VideoError, match="longer than"):
        video.process(clip, model.find, Recorder().send, max_seconds=2)
    assert model.calls == 0


def test_unreadable_file_is_refused(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"this is not a video")
    with pytest.raises(video.VideoError, match="Could not read"):
        video.process(broken, FakeModel().find, Recorder().send)


# ---------- the copied demo code: thresholds per class ----------

def test_select_reads_preset_fa_5_from_config(tmp_path):
    cfg = {"default_model": "studentA", "default_preset": "fa_5", "imgsz": 640,
           "models": {"studentA": {"pt": "models/studentA_best.pt", "openvino": "models/studentA_best_openvino_model",
                                   "presets": {"fa_5": {"fire": 0.21, "smoke": 0.29}}}}}
    sel = fire_smoke.select(cfg, "studentA", "fa_5", tmp_path)
    assert sel["thr"] == {0: 0.29, 1: 0.21} and sel["imgsz"] == 640
    assert sel["openvino"] == tmp_path / "studentA_best_openvino_model"
    with pytest.raises(SystemExit):
        fire_smoke.select(cfg, "studentA", "fa_99", tmp_path)


def test_detect_drops_boxes_below_their_own_class_threshold():
    class Model:
        def predict(self, frame, conf, imgsz, device, verbose):
            self.conf = conf
            rows = [[0, 0, 10, 10, 0.25, 1],   # fire 0.25 >= 0.21: kept
                    [0, 0, 10, 10, 0.25, 0],   # smoke 0.25 < 0.29: dropped
                    [0, 0, 10, 10, 0.30, 0],   # smoke 0.30: kept
                    [0, 0, 10, 10, 0.20, 1]]   # fire 0.20 < 0.21: dropped
            return [SimpleNamespace(boxes=SimpleNamespace(data=SimpleNamespace(tolist=lambda: rows)))]

    model = Model()
    sel = {"thr": {0: 0.29, 1: 0.21}, "imgsz": 640}
    boxes, _ = fire_smoke.detect(model, None, sel, "cpu")
    assert [(c, p) for c, p, *_ in boxes] == [(1, 0.25), (0, 0.30)]
    assert model.conf == 0.21  # predicts at the lower threshold, like the demo


def test_missing_model_stops_with_a_clear_message(tmp_path):
    with pytest.raises(SystemExit, match="Model not found"):
        fire_smoke.Detector(tmp_path, None, None, "intel:cpu")


def test_model_is_warmed_up_before_the_first_real_frame(tmp_path, monkeypatch):
    (tmp_path / "config.json").write_text(
        '{"default_model": "studentA", "default_preset": "fa_5", "imgsz": 640, "models": {"studentA": {"pt": "a.pt",'
        ' "openvino": "a_openvino", "presets": {"fa_5": {"fire": 0.21, "smoke": 0.29}}}}}')
    (tmp_path / "a.pt").touch()
    seen = []
    monkeypatch.setattr(fire_smoke, "load", lambda sel, device: ("model", device))
    monkeypatch.setattr(fire_smoke, "detect", lambda model, frame, sel, device: (seen.append(frame.shape), ([], 1.0))[1])
    fire_smoke.Detector(tmp_path, None, None, "intel:cpu")
    assert seen == [(480, 640, 3), (720, 1280, 3), (1280, 720, 3)]


# ---------- a full job with a fake backend ----------

class FakeBackend:
    def __init__(self, clip=None, fail_detections=False):
        self.clip, self.fail_detections = clip, fail_detections
        self.statuses, self.detections = [], []
        self.parts, self.copies = [], []

    def download(self, upload_id, target):
        if self.clip is None:
            raise jobs.httpx2.ConnectError("backend down")
        target.write_bytes(self.clip.read_bytes())

    def status(self, upload_id, **body):
        self.statuses.append(body)

    def detection(self, body):
        if self.fail_detections:
            raise jobs.httpx2.ConnectError("backend down")
        self.detections.append(body)
        return "created"

    def boxes(self, upload_id, part):
        self.parts.append(part)

    def playable_copy(self, upload_id, path):
        self.copies.append(path.read_bytes())


def test_job_reports_processing_detections_then_done(tmp_path):
    clip = make_video(tmp_path / "a.avi", seconds=2, fps=25)
    backend = FakeBackend(clip)
    upload_id = str(uuid.uuid4())
    outcome = jobs.run_job(upload_id, 600, FakeModel(lambda k: [fire(0.5)]).find, backend)
    assert outcome["status"] == "DONE"
    assert backend.statuses[0] == {"status": "PROCESSING", "progress_percent": 0}
    assert backend.statuses[-1] == {"status": "DONE", "duration_seconds": 2.0}
    assert len(backend.detections) == 2
    first = backend.detections[0]
    assert first["source_type"] == "UPLOAD" and first["upload_id"] == upload_id
    assert first["event_type"] == "FIRE" and first["confidence"] == 0.5
    assert first["video_offset_seconds"] == 0.0 and first["image_base64"]


def test_job_reports_a_too_long_video_as_failed(tmp_path):
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=3, fps=25))
    outcome = jobs.run_job(str(uuid.uuid4()), 2, FakeModel().find, backend)
    assert outcome["status"] == "FAILED"
    assert backend.statuses[-1] == {"status": "FAILED", "failure_reason": "Video is longer than 0.0333333 minutes"}


def test_job_reports_a_backend_problem_as_failed(tmp_path):
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=1, fps=25), fail_detections=True)
    outcome = jobs.run_job(str(uuid.uuid4()), 600, FakeModel(lambda k: [fire(0.5)]).find, backend)
    assert outcome == {**outcome, "status": "FAILED", "reason": "Could not reach the backend"}


def test_temporary_video_copy_is_deleted(tmp_path, monkeypatch):
    seen = []
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=1, fps=25))
    original = backend.download
    backend.download = lambda upload_id, target: (seen.append(target), original(upload_id, target))
    jobs.run_job(str(uuid.uuid4()), 600, FakeModel().find, backend)
    assert seen and not seen[0].exists()


# ---------- what Security sees on the playing video ----------

def test_boxes_of_every_checked_frame_are_sent_in_parts(tmp_path):
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=4, fps=25))
    jobs.run_job(str(uuid.uuid4()), 600, FakeModel(lambda k: [fire(0.5)] if k == 5 else []).find, backend)
    frames = [f for part in backend.parts for f in part["frames"]]
    assert len(backend.parts) > 1 and [f["t"] for f in frames] == [round(k / 5, 3) for k in range(20)]
    assert [len(f["boxes"]) for f in frames] == [0] * 5 + [1] + [0] * 14
    assert frames[5]["boxes"][0] == {"label": "FIRE", "confidence": 0.5, "x1": 0.0312, "y1": 0.0417,
                                     "x2": 0.1875, "y2": 0.25, "group": False}  # parts of 320 x 240


def test_a_video_browsers_cannot_play_is_copied(tmp_path):
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=2, fps=30, size=(1280, 720)))
    jobs.run_job(str(uuid.uuid4()), 600, FakeModel().find, backend)
    (tmp_path / "copy.webm").write_bytes(backend.copies[0])
    copy = cv2.VideoCapture(str(tmp_path / "copy.webm"))
    count = 0
    while copy.read()[0]:
        count += 1
    # Smaller and with half of the frames, but just as long, so the boxes stay in time.
    assert count == 30 and (copy.get(cv2.CAP_PROP_FRAME_WIDTH), copy.get(cv2.CAP_PROP_FPS)) == (640, 15)


def test_the_copy_is_there_before_the_first_alert(tmp_path):
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=2, fps=25))
    copies_at_alert = []
    send = backend.detection
    backend.detection = lambda body: (copies_at_alert.append(len(backend.copies)), send(body))[1]
    jobs.run_job(str(uuid.uuid4()), 600, FakeModel(lambda k: [fire(0.5)]).find, backend)
    assert copies_at_alert and set(copies_at_alert) == {1}


def test_the_check_does_not_wait_for_the_copy_of_a_long_video(tmp_path, monkeypatch):
    """The copy comes while the models work, not only when the check ends."""
    monkeypatch.setattr(jobs, "COPY_FIRST_SECONDS", 0)
    backend, arrived = FakeBackend(make_video(tmp_path / "a.avi", seconds=2, fps=25)), threading.Event()
    save = backend.playable_copy
    backend.playable_copy = lambda *args: (save(*args), arrived.set())
    in_time = []

    def find(frame):
        in_time.append(arrived.wait(20))  # the check waits here, so the copy has to come by itself
        return []

    assert jobs.run_job(str(uuid.uuid4()), 600, find, backend)["status"] == "DONE"
    assert in_time and all(in_time) and len(backend.copies) == 1


def test_no_copy_is_sent_for_a_video_that_was_refused(tmp_path, monkeypatch):
    started = threading.Event()

    def slow_copy(path, target, stop):
        started.set()
        while not stop():
            time.sleep(0.01)
        return False

    monkeypatch.setattr(jobs, "write_copy", slow_copy)
    monkeypatch.setattr(jobs, "COPY_FIRST_SECONDS", 0.1)
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=3, fps=25))
    assert jobs.run_job(str(uuid.uuid4()), 2, FakeModel().find, backend)["status"] == "FAILED"
    assert started.is_set() and backend.copies == []


def test_a_copy_stops_when_it_is_told_to(tmp_path):
    clip, asked = make_video(tmp_path / "a.avi", seconds=2, fps=25), []
    assert video.write_copy(clip, tmp_path / "c.webm", lambda: asked.append(1) or len(asked) > 5) is False
    assert len(asked) == 6


def test_a_problem_with_the_copy_does_not_stop_the_check(tmp_path, monkeypatch):
    def broken(*_):
        raise RuntimeError("no encoder")

    monkeypatch.setattr(jobs, "write_copy", broken)
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=1, fps=25))
    assert jobs.run_job(str(uuid.uuid4()), 600, FakeModel().find, backend)["status"] == "DONE"


@pytest.mark.parametrize("start, codec, expected", [
    (b"\0\0\0\x18ftypmp42", "avc1", True), (b"\0\0\0\x18ftypqt  ", "h264", True),
    (b"\0\0\0\x18ftypisom", "av01", True), (b"\0\0\0\x18ftypmp42", "hvc1", False), (b"RIFF\0\0\0\0AVI ", "H264", False)])
def test_which_videos_browsers_can_play(tmp_path, start, codec, expected):
    (tmp_path / "v").write_bytes(start)
    cap = SimpleNamespace(get=lambda prop: float(cv2.VideoWriter_fourcc(*codec)))
    assert video.browser_can_play(tmp_path / "v", cap) is expected


def test_a_problem_with_the_boxes_does_not_stop_the_check(tmp_path):
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=1, fps=25))

    def down(*_):
        raise jobs.httpx2.ConnectError("down")

    down.__name__ = "boxes"
    backend.boxes = backend.playable_copy = down
    assert jobs.run_job(str(uuid.uuid4()), 600, FakeModel().find, backend)["status"] == "DONE"


# ---------- the /jobs route ----------

@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "safety_service_key", KEY)
    backend = FakeBackend(make_video(tmp_path / "a.avi", seconds=1, fps=25))
    main.app.state.find = FakeModel(lambda k: [smoke(0.5)]).find
    main.app.state.backend = backend
    with TestClient(main.app) as client:
        yield client, backend
    main.app.state.find = None
    main.app.state.backend = None


def test_jobs_need_the_service_key(service):
    client, _ = service
    body = {"upload_id": str(uuid.uuid4()), "max_seconds": 600}
    assert client.post("/jobs", json=body).status_code == 401
    assert client.post("/jobs", json=body, headers={"X-Service-Key": "wrong"}).status_code == 401


def test_job_is_processed_in_the_background(service):
    client, backend = service
    response = client.post("/jobs", json={"upload_id": str(uuid.uuid4()), "max_seconds": 600},
                           headers={"X-Service-Key": KEY})
    assert response.status_code == 202
    main.app.state.worker.queue.join()
    assert backend.statuses[-1]["status"] == "DONE"
    assert [d["event_type"] for d in backend.detections] == ["SMOKE"]


def test_job_input_is_checked(service):
    client, _ = service
    headers = {"X-Service-Key": KEY}
    assert client.post("/jobs", json={"upload_id": "not-a-uuid", "max_seconds": 600}, headers=headers).status_code == 422
    assert client.post("/jobs", json={"upload_id": str(uuid.uuid4()), "max_seconds": 0}, headers=headers).status_code == 422


def test_health(service):
    client, _ = service
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["sample_fps"] == settings.sample_fps
