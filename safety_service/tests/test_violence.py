"""Violence on uploaded videos: sliding windows, the score rules, people and groups, preprocessing and
the score script, with a fake model. The last tests use the real models and are skipped without them."""
import csv
import sys
import threading
import time
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest

import jobs
import main
import video
import violence
import violence_expc as expc
import violence_mnv4 as mnv4
import violence_s3d as s3d
from config import Settings, settings
from video import process
from violence import Score, ViolenceScan, window_indices
from violence_rules import Confirmation, Rules

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import violence_scores  # noqa: E402

FLOOR, ALERT, FAST = 0.53, 0.69, 0.85
REAL = Settings.model_fields["violence_model_dir"].default


def needs(*files):
    return pytest.mark.skipif(not all((REAL / f).is_file() for f in files), reason="model files are not on this computer")


needs_mnv4 = needs(violence.MNV4_FILE, violence.PEOPLE_FILE)
needs_s3d = needs(violence.OPENVINO_FILE, violence.CHECKPOINT_FILE, violence.PEOPLE_FILE)
needs_expc = needs(violence.EXPC_FILE, violence.EXPC_PEOPLE_FILE)


def make_video(path, seconds, fps=30, size=(320, 240)):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    for n in range(round(seconds * fps)):
        frame = np.full((size[1], size[0], 3), 60, np.uint8)
        x = 20 + (n * 7) % (size[0] - 80)
        cv2.rectangle(frame, (x, 60), (x + 40, 160), (200, 180, 90), -1)
        writer.write(frame)
    writer.release()
    return path


class FakeViolence:
    """Gives the k-th window the k-th score, and remembers the frames it received."""
    full_frames, evidence = (0, 5, 9, 10, 15), 10

    def __init__(self, scores=(0.1,), people=(0,), close=False):
        self.scores, self.people, self.close, self.windows = scores, people, close, []

    def score_window(self, frames, full):
        k = len(self.windows)
        self.windows.append((frames, full))
        return Score(0.5, self.scores[k % len(self.scores)], self.people[k % len(self.people)], 1.0, [[5, 5, 50, 90]],
                     people_close=self.close)


class FakeBackend:
    def __init__(self, clip):
        self.clip, self.statuses, self.detections = clip, [], []
        self.answers, self.parts = {}, []

    def download(self, upload_id, target):
        target.write_bytes(self.clip.read_bytes())

    def status(self, upload_id, **body):
        self.statuses.append(body)

    def detection(self, body):
        self.detections.append(body)
        return self.answers.get(body["event_type"], "created")

    def boxes(self, upload_id, part):
        self.parts.append(part)

    def playable_copy(self, upload_id, path):
        pass


def job(clip, model, find=lambda frame: []):
    backend = FakeBackend(clip)
    outcome = jobs.run_job(str(uuid.uuid4()), 600, find, backend, violence=model)
    return outcome, backend


# ---------- windows ----------

def test_a_window_is_16_frames_over_2_seconds_and_starts_every_2_seconds():
    windows = list(window_indices(30, 301))
    assert windows[0].tolist() == list(range(0, 61, 4))
    assert [int(w[0]) for w in windows] == [0, 60, 120, 180, 240]
    assert all(len(w) == 16 for w in windows)


def test_the_end_of_the_video_is_checked_too():
    assert [(int(w[0]), int(w[-1])) for w in window_indices(30, 150)] == [(0, 60), (60, 120), (89, 149)]


def test_a_short_video_gives_one_window_with_the_notebooks_frames():
    [window] = window_indices(25, 20)
    assert window.tolist() == expc.compute_adaptive_indices(20, 25).tolist()


@pytest.mark.parametrize("fps", [5, 12, 25, 29.97, 60])
def test_frame_numbers_are_always_valid(fps):
    for total in (1, 2, 16, 61, 200, 607):
        windows = list(window_indices(fps, total))
        assert windows and all(0 <= i < total for w in windows for i in w)


def test_every_window_is_scored_while_the_video_is_read(tmp_path):
    model = FakeViolence()
    seen = []
    result = process(make_video(tmp_path / "a.avi", 7), lambda f: [], None,
                     start_violence=lambda fps, total, send: ViolenceScan(model, fps, total, lambda s, f: seen.append(s.offset)))
    assert result.violence_windows == 4 and seen == [1.33, 3.33, 5.33, 6.3]
    for frames, full in model.windows:
        assert len(frames) == 16 and frames[0].shape == (224, 224, 3)
        assert list(full) == [0, 5, 9, 10, 15]
        assert {f.shape for f in full.values()} == {(240, 320, 3)}  # people are counted on full frames


@pytest.mark.parametrize("total", [0, 500])
def test_wrong_or_unknown_length_still_scores_the_video(total):
    model = FakeViolence()
    scan = ViolenceScan(model, 30, total, lambda s, f: None)
    for n in range(100):  # 100 real frames: one full window, then 40 of the 60 frames of the next
        scan.add(n, np.full((48, 64, 3), n, np.uint8))
    scan.finish()
    assert scan.scored == 2
    assert model.windows[1][0][-1][0, 0, 0] == model.windows[1][0][9][0, 0, 0] == 96  # last frame repeated


# ---------- what is sent to the backend ----------

def test_scores_from_borderline_up_are_sent_with_evidence_and_time(tmp_path):
    model = FakeViolence(scores=(0.90, FLOOR - 0.001, FLOOR, ALERT), people=(0, 4, 1, 3), close=True)
    outcome, backend = job(make_video(tmp_path / "a.avi", 8.1), model)
    assert outcome["status"] == "DONE" and outcome["result"].violence_windows == 4
    sent = [(d["event_type"], d["confidence"], d["video_offset_seconds"]) for d in backend.detections]
    assert sent == [("VIOLENCE", 0.9, 1.33), ("VIOLENCE", FLOOR, 5.33), ("VIOLENCE", ALERT, 7.33)]
    assert [d["people_count"] for d in backend.detections] == [0, 1, 3]  # the backend applies the people rule
    assert [d["confirmed"] for d in backend.detections] == [True, False, False]
    assert all(d["source_type"] == "UPLOAD" and d["image_base64"] and d["people_close"] for d in backend.detections)


def test_the_second_window_in_a_row_is_confirmed(tmp_path):
    model = FakeViolence(scores=(0.7, 0.7, 0.2, 0.7, 0.58, 0.7), people=(2,))
    _, backend = job(make_video(tmp_path / "a.avi", 12.1), model)
    assert [(d["confidence"], d["confirmed"]) for d in backend.detections] == [
        (0.7, False), (0.7, True), (0.7, False), (0.58, False), (0.7, False)]


# ---------- fire and violence in one video ----------

def test_both_models_show_what_they_see_until_there_is_a_fire(tmp_path):
    model = FakeViolence(scores=(0.7, 0.7, 0.7, 0.1), people=(3,))
    model.people_in = lambda frame: [(0, 0, 160, 120, True)]
    calls = []

    def find(frame):  # 5 frames per second: the fire starts at 5 s
        calls.append(1)
        return [(1, 0.7, 0, 0, 32, 24)] if len(calls) > 25 else [(0, 0.4, 0, 0, 32, 24)]

    backend = FakeBackend(make_video(tmp_path / "a.avi", 8.1))
    backend.answers = {"FIRE": "created"}
    original = backend.detection

    def detection(body):  # the backend's rule: no violence while a fire is open
        answer = original(body)
        fire = any(d["event_type"] == "FIRE" for d in backend.detections)
        return "logged_suppressed_fire_active" if body["event_type"] == "VIOLENCE" and fire else answer

    backend.detection = detection
    jobs.run_job(str(uuid.uuid4()), 600, find, backend, violence=model)
    frames = [f for p in backend.parts for f in p["frames"]]
    windows = [w for p in backend.parts for w in p["windows"]]
    labels = lambda f: [b["label"] for b in f["boxes"]]  # noqa: E731
    assert all(labels(f) == ["SMOKE", "PERSON"] for f in frames if f["t"] < 4.9)
    assert all(labels(f) == ["FIRE"] for f in frames if f["t"] > 6.1)
    assert [(w["start"], w["alarm"], w["off_by_fire"]) for w in windows] == [
        (0, "POSSIBLE_VIOLENCE", False), (2, "VIOLENCE", False), (4, None, True), (6, None, False)]
    assert backend.statuses[-1]["max_people_count"] == 3
    assert backend.parts[0]["fire_from"] is None and 5 <= backend.parts[-1]["fire_from"] < 6


def test_people_are_not_counted_after_a_fire(tmp_path):
    model = FakeViolence(people=(2, 9))
    backend = FakeBackend(make_video(tmp_path / "a.avi", 4.1))
    calls = []

    def find(frame):
        calls.append(1)
        return [(1, 0.7, 0, 0, 32, 24)] if len(calls) > 12 else []

    jobs.run_job(str(uuid.uuid4()), 600, find, backend, violence=model)
    assert backend.statuses[-1]["max_people_count"] == 2


def test_a_fire_the_backend_ignored_turns_nothing_off(tmp_path):
    model = FakeViolence(people=(1,))
    model.people_in = lambda frame: [(0, 0, 160, 120, False)]
    backend = FakeBackend(make_video(tmp_path / "a.avi", 3))
    backend.answers = {"FIRE": "ignored_cooldown"}
    jobs.run_job(str(uuid.uuid4()), 600, lambda f: [(1, 0.7, 0, 0, 32, 24)], backend, violence=model)
    assert all(len(f["boxes"]) == 2 for p in backend.parts for f in p["frames"])


def test_a_slow_violence_window_does_not_hold_up_fire_and_smoke(tmp_path):
    model, busy, overlapped = FakeViolence(people=(2,)), threading.Event(), []
    original = model.score_window

    def slow(frames, full):
        busy.set()
        time.sleep(0.3)
        busy.clear()
        return original(frames, full)

    model.score_window = slow
    job(make_video(tmp_path / "a.avi", 6.1), model, lambda frame: overlapped.append(busy.is_set()) or [])
    assert any(overlapped)


def test_a_fight_before_the_fire_is_reported_before_it(tmp_path):
    model = FakeViolence(scores=(0.9, 0.1), people=(2,))
    original, calls = model.score_window, []
    model.score_window = lambda *args: time.sleep(0.4) or original(*args)

    def find(frame):  # the fire starts at 2.4 s, while the first window is still being scored
        calls.append(1)
        return [(1, 0.7, 0, 0, 32, 24)] if len(calls) > 12 else []

    _, backend = job(make_video(tmp_path / "a.avi", 4.1), model, find)
    assert [d["event_type"] for d in backend.detections][:2] == ["VIOLENCE", "FIRE"]


def test_a_problem_in_a_background_window_fails_the_job(tmp_path):
    model = FakeViolence()

    def broken(*_):
        raise RuntimeError("model")

    model.score_window = broken
    outcome, backend = job(make_video(tmp_path / "a.avi", 4.1), model)
    assert outcome["status"] == "FAILED" and backend.statuses[-1]["status"] == "FAILED"


def test_the_limits_go_with_the_boxes_and_people_are_found_in_every_second_frame(tmp_path):
    model, counted = FakeViolence(), []
    model.people_in = lambda frame: counted.append(1) or [(0, 0, 160, 120, False)]
    backend = FakeBackend(make_video(tmp_path / "a.avi", 2))
    jobs.run_job(str(uuid.uuid4()), 600, lambda f: [], backend, violence=model, limits={"fire": 0.21, "smoke": 0.29})
    frames = [f for p in backend.parts for f in p["frames"]]
    assert len(frames) == 10 and len(counted) == 5 and all(len(f["boxes"]) == 1 for f in frames)
    assert backend.parts[0]["limits"] == {"fire": 0.21, "smoke": 0.29, "violence": ALERT, "possible_violence": FLOOR}


def test_a_slow_check_is_reported_every_second(tmp_path, monkeypatch):
    monkeypatch.setattr(video, "REPORT_SECONDS", 0.0)
    _, backend = job(make_video(tmp_path / "a.avi", 2), None)
    assert len(backend.parts) == 10  # after every checked frame


# ---------- the score rules ----------

def test_the_default_rules_are_the_handoffs_numbers():
    assert Rules.of(Settings(_env_file=None)) == Rules() == Rules(0.53, 0.69, 0.85, 0.85, 0.75)


@pytest.mark.parametrize("score, people, confirmed, state", [
    (0.5299, 5, False, "No violence"), (0.53, 2, False, "Borderline, needs review"),
    (0.6899, 2, False, "Borderline, needs review"), (0.69, 2, False, "Borderline, needs review"),
    (0.69, 2, True, "Violence"), (0.74, 1, False, "Too few people, only logged"),
    (0.75, 1, True, "Violence"), (0.84, 0, False, "Too few people, only logged"), (0.85, 0, True, "Violence")])
def test_state(score, people, confirmed, state):
    assert Rules().state(score, people, confirmed) == state


@pytest.mark.parametrize("windows, expected", [
    ([(0.85, 2, 1)], [True]),                                        # very high: at once
    ([(0.84, 2, 1)], [False]),
    ([(0.69, 2, 1), (0.69, 2, 3)], [False, True]),
    ([(0.8, 2, 1), (0.68, 2, 3), (0.8, 2, 5)], [False, False, False]),  # not in a row
    ([(0.74, 1, 1), (0.8, 2, 3)], [False, False]),                   # 1 person needs 0.75, so it does not count
    ([(0.75, 1, 1), (0.8, 2, 3)], [False, True]),
    ([(0.85, 0, 1), (0.7, 2, 3)], [True, True]),
    ([(0.8, 2, 1), (0.8, 2, 1.4)], [False, False]),                  # almost the same moment
    ([(0.8, 2, 1), (0.8, 2, 3), (0.8, 2, 3.2)], [False, True, True])])
def test_confirmation(windows, expected):
    confirmation = Confirmation(Rules())
    assert [confirmation.add(*w) for w in windows] == expected


def test_fire_and_violence_are_found_in_the_same_pass(tmp_path):
    _, backend = job(make_video(tmp_path / "a.avi", 2.1), FakeViolence(scores=(0.8,)), lambda f: [(1, 0.7, 1, 1, 9, 9)])
    assert {d["event_type"] for d in backend.detections} == {"FIRE", "VIOLENCE"}


def test_people_count_is_reported_live_and_the_highest_is_kept(tmp_path):
    model = FakeViolence(people=(3, 9, 2))
    _, backend = job(make_video(tmp_path / "a.avi", 6.1), model)
    live = [(s["people_count"], s["max_people_count"]) for s in backend.statuses if "people_count" in s]
    assert (3, 3) in live and (9, 9) in live
    assert backend.statuses[-1]["status"] == "DONE" and backend.statuses[-1]["max_people_count"] == 9
    assert backend.detections == []  # a crowd is never a detection


def test_without_the_violence_model_nothing_about_people_is_sent(tmp_path):
    _, backend = job(make_video(tmp_path / "a.avi", 2.1), None)
    assert not any("max_people_count" in s for s in backend.statuses)


def test_the_service_gives_the_worker_the_rules(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(settings, "safety_service_key", "k")
    model = FakeViolence()
    monkeypatch.setattr(main.app.state, "find", lambda f: [], raising=False)
    monkeypatch.setattr(main.app.state, "violence", model, raising=False)
    with TestClient(main.app):
        worker = main.app.state.worker
        assert worker.violence.shared.model is model
        assert worker.rules == Rules.of(settings)


# ---------- preprocessing, groups and bystanders ----------

def test_s3d_preprocessing():
    frames = [np.full((120, 160, 3), (255, 0, 51), np.uint8)] * 16
    x = s3d.preprocess_16_rgb_for_s3d(frames)
    assert x.shape == (1, 3, 16, 224, 224) and x.dtype == np.float32
    expected = (np.array([1, 0, 0.2]) - [0.43216, 0.394666, 0.37645]) / [0.22803, 0.22145, 0.216989]
    assert x[0, :, 7, 100, 100] == pytest.approx(expected, abs=1e-5)  # RGB order, the whole frame


def test_calibration_gives_the_handoffs_threshold():
    logit = np.log(0.4331 / (1 - 0.4331))
    raw, calibrated = s3d.calibrate_logit(logit)
    assert raw == pytest.approx(0.4331) and calibrated == pytest.approx(0.45, abs=1e-3)


def people(*xs, height=200, y=300):
    return np.array([[x, y - height, x + 80, y] for x in xs], np.float32)


# ---------- the new model: its own preprocessing and groups ----------

def test_mnv4_preprocessing():
    frames = [np.full((60, 80, 3), (255, 0, 51), np.uint8)] * 16
    x = mnv4.preprocess(frames)
    assert x.shape == (1, 3, 16, 224, 224) and x.dtype == np.float32
    assert x[0, :, 3, 100, 100] == pytest.approx([(1 - 0.485) / 0.229, -0.456 / 0.224, (0.2 - 0.406) / 0.225], abs=1e-5)


def test_mnv4_groups():
    found = mnv4.find_groups(people(0, 100, 200))
    assert [g["member_idxs"] for g in found["groups"]] == [[0, 1, 2]] and found["has_close_pair"]
    pair = mnv4.find_groups(people(0, 100))
    assert pair["groups"] == [] and pair["has_close_pair"]
    assert not mnv4.find_groups(people(0, 2000))["has_close_pair"]
    for few in (np.zeros((0, 4)), people(0)):
        assert mnv4.find_groups(few)["groups"] == []


def test_mnv4_leaves_calm_people_out_of_a_violent_group_of_three_too():
    boxes = people(0, 100, 200)
    [group] = mnv4.find_groups(boxes)["groups"]
    assert mnv4.without_calm_bystanders(group, boxes, *moving(boxes, [0, 1]))["member_idxs"] == [0, 1]
    assert mnv4.without_calm_bystanders(group, boxes, *moving(boxes, []))["size"] == 3


def test_another_mnv4_file_is_refused(tmp_path):
    file = tmp_path / violence.MNV4_FILE
    file.parent.mkdir()
    for path in (file, file.with_suffix(".bin"), tmp_path / violence.PEOPLE_FILE):
        path.write_bytes(b"something else")
    with pytest.raises(SystemExit, match="wrong SHA-256"):
        violence.load_model("mnv4", tmp_path)
    with pytest.raises(SystemExit, match="runs on the CPU"):
        violence.load_model("mnv4", tmp_path, "cuda")


def test_three_people_close_together_are_a_group():
    found = s3d.detect_depth_aware_groups(people(0, 100, 200))
    assert [g["size"] for g in found["groups"]] == [3] and found["has_close_pair"]


@pytest.mark.parametrize("boxes, close", [
    (people(), False), (people(0), False), (people(0, 100), True), (people(0, 500, 1000), False)])
def test_no_group(boxes, close):
    found = s3d.detect_depth_aware_groups(boxes)
    assert found["groups"] == [] and found["has_close_pair"] is close and found["n_persons"] == len(boxes)


def test_someone_far_in_the_background_is_not_in_the_group():
    boxes = np.concatenate([people(0, 100, 200), people(120, height=60, y=160)])
    [group] = s3d.detect_depth_aware_groups(boxes)["groups"]
    assert group["member_idxs"] == [0, 1, 2]


def test_two_separate_groups_are_found_from_left_to_right():
    found = s3d.detect_depth_aware_groups(people(1000, 1100, 1200, 0, 100, 200))
    assert [g["member_idxs"] for g in found["groups"]] == [[3, 4, 5], [0, 1, 2]]


def moving(boxes, who, size=(340, 560)):
    """Two frames in which only these people change."""
    before, now_ = np.zeros((*size, 3), np.uint8), np.zeros((*size, 3), np.uint8)
    for i in who:
        x1, y1, x2, y2 = boxes[i].astype(int)
        now_[y1:y2, x1:x2] = 120
    return now_, before


def test_a_calm_bystander_leaves_a_group_of_four():
    boxes = people(0, 100, 200, 300)
    [group] = s3d.detect_depth_aware_groups(boxes)["groups"]
    kept = s3d.without_calm_bystanders(group, boxes, *moving(boxes, [0, 1, 2]))
    assert (group["size"], kept["size"], kept["member_idxs"]) == (4, 3, [0, 1, 2])
    assert kept["hull"][:, 0, 0].max() == 280


def test_the_group_stays_when_nobody_moves_or_it_has_only_three_people():
    boxes = people(0, 100, 200, 300)
    [group] = s3d.detect_depth_aware_groups(boxes)["groups"]
    assert s3d.without_calm_bystanders(group, boxes, *moving(boxes, []))["size"] == 4
    three = people(0, 100, 200)
    [group] = s3d.detect_depth_aware_groups(three)["groups"]
    assert s3d.without_calm_bystanders(group, three, *moving(three, [0, 1]))["size"] == 3


def test_evidence_shows_the_group_and_no_boxes_around_others():
    boxes = people(0, 100, 200, 470)
    score = Score(0.9, 0.9, 4, 4, boxes.tolist(), groups=s3d.detect_depth_aware_groups(boxes)["groups"], violent=True)
    image = violence.draw_people(np.zeros((340, 560, 3), np.uint8), score, confirmed=True)
    colors = {tuple(int(v) for v in c) for c in image.reshape(-1, 3)}
    assert {violence.VIOLENT_COLOR, violence.NAME_COLOR[True]} <= colors and violence.GROUP_COLOR not in colors
    assert not image[:, 440:].any()  # the fourth person stands apart


@pytest.mark.parametrize("confirmed, name", [(True, "Violence"), (False, "Possible violence")])
def test_every_box_on_a_saved_picture_has_its_name(monkeypatch, confirmed, name):
    written = []
    monkeypatch.setattr(violence, "draw_names", lambda picture, names: written.extend(names))
    boxes = people(0, 300)
    violence.draw_people(np.zeros((340, 560, 3), np.uint8), Score(0.9, 0.9, 2, 2, boxes.tolist()), confirmed)
    assert [(n[0], n[1], n[2]) for n in written] == [(name, 0, 100), (name, 300, 100)]


def test_names_do_not_cover_each_other(monkeypatch):
    tops = []
    original = cv2.rectangle
    monkeypatch.setattr(video.cv2, "rectangle", lambda p, a, b, *rest: tops.append((a[1], b[1])) or original(p, a, b, *rest))
    video.draw_names(np.zeros((340, 560, 3), np.uint8), [("Violence", x, 100, (0, 0, 190)) for x in (50, 60, 70)])
    assert all(low[1] <= high[0] for low, high in zip(tops, tops[1:])) and len(tops) == 3


# ---------- model files ----------

def test_missing_model_files_stop_with_a_clear_message(tmp_path):
    for name in ("mnv4", "s3d", "expC"):
        with pytest.raises(SystemExit, match="Model not found"):
            violence.load_model(name, tmp_path)


def test_another_checkpoint_is_refused(tmp_path):
    (tmp_path / violence.CHECKPOINT_FILE).write_bytes(b"something else")
    with pytest.raises(SystemExit, match="wrong SHA-256"):
        violence.load_checkpoint(tmp_path / violence.CHECKPOINT_FILE)


# ---------- the script for comparing scores ----------

@pytest.fixture
def script(monkeypatch, capsys):
    def run(folder, model, *options):
        monkeypatch.setattr(violence_scores, "load_model", lambda *_: model)
        violence_scores.main([str(folder), *options])
        return capsys.readouterr().out
    return run


def test_score_script_prints_and_saves_the_table(tmp_path, script):
    make_video(tmp_path / "a.avi", 1)
    (tmp_path / "broken.mp4").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignored")
    printed = script(tmp_path, FakeViolence(scores=(0.6,), people=(7,)), "--csv", str(tmp_path / "out.csv"))
    assert "could not be read" in printed and "Final state, 1 videos: Borderline, needs review 1" in printed
    rows = list(csv.reader((tmp_path / "out.csv").open(encoding="utf-8-sig")))
    assert rows[0] == violence_scores.COLUMNS and len(rows) == 3
    assert rows[1] == ["a.avi", "0.5000", "0.6000", "7", "Borderline, needs review (crowded)",
                       "Borderline, needs review", "UNKNOWN", "0.97"]


@pytest.mark.parametrize("scores, people, score, state, alone", [
    ((0.2, 0.9), (8, 2), "0.9000", "Violence (crowded)", "Violence"),
    ((0.7, 0.7), (2,), "0.7000", "Violence", "Violence"),                              # two in a row
    ((0.2, 0.7), (2,), "0.7000", "Borderline, needs review", "Violence"),
    ((0.84, 0.6), (0, 2), "0.6000", "Borderline, needs review", "Borderline, needs review"),  # strongest result first
    ((0.84, 0.2), (0,), "0.8400", "Too few people, only logged", "Violence")])
def test_score_script_with_all_windows_follows_the_rules(tmp_path, script, scores, people, score, state, alone):
    make_video(tmp_path / "a.avi", 4.1)
    printed = script(tmp_path, FakeViolence(scores=scores, people=people), "--windows", "--csv", str(tmp_path / "o.csv"))
    row = list(csv.reader((tmp_path / "o.csv").open(encoding="utf-8-sig")))[1]
    assert (row[2], row[4], row[5]) == (score, state, alone) and state.split(" (")[0] in printed


def test_score_script_needs_a_folder_with_videos(tmp_path):
    with pytest.raises(SystemExit, match="No videos"):
        violence_scores.main([str(tmp_path)])
    with pytest.raises(SystemExit, match="Not a folder"):
        violence_scores.main([str(tmp_path / "missing")])


# ---------- the real models (skipped when their files are missing) ----------

@pytest.fixture(scope="module")
def real():
    return violence.load_model("s3d", REAL)


@needs_mnv4
def test_the_new_model_in_the_app(tmp_path):
    """The whole path of an upload with the real files, which also checks their SHA-256."""
    model = violence.load_model("mnv4", REAL)
    clip, ours = make_video(tmp_path / "a.avi", 61 / 30, size=(640, 360)), []
    process(clip, lambda f: [], None,
            start_violence=lambda fps, total, send: ViolenceScan(model, fps, total, lambda s, f: ours.append(s)))
    [ours], middle = ours, violence.score_center(model, clip)
    assert ours.calibrated == pytest.approx(middle.calibrated, abs=1e-5)
    assert ours.calibrated < FLOOR and not ours.violent  # a moving box is not a fight


@needs_s3d
def test_the_model_files_are_the_ones_from_the_handoff():
    assert violence.sha256(REAL / violence.CHECKPOINT_FILE) == s3d.S3D_SHA256
    assert violence.sha256(REAL / violence.PEOPLE_FILE) == s3d.YOLO_SHA256


@needs_s3d
def test_openvino_scores_equal_pytorch(real, tmp_path):
    model = violence.load_checkpoint(REAL / violence.CHECKPOINT_FILE)  # strict=True
    for seed in range(3):
        frames = list(np.random.default_rng(seed).integers(0, 255, (16, 90, 160, 3), np.uint8))
        x = s3d.preprocess_16_rgb_for_s3d(frames)
        assert real.logit(x) == pytest.approx(violence.torch_logit(model, x), abs=1e-3)


@needs_s3d
@pytest.mark.skipif(not (REAL / violence.PEOPLE_OPENVINO).is_dir(), reason="the people counter is not exported")
def test_the_fast_people_counter_finds_the_same_people(real):
    from ultralytics.utils import ASSETS
    assert real.people_device == "intel:cpu"
    street = cv2.cvtColor(cv2.imread(str(ASSETS / "bus.jpg")), cv2.COLOR_BGR2RGB)
    for picture in (street, street[300:900], cv2.resize(street, (640, 480))):  # other shapes: tall, wide, camera
        original = violence.YOLO(str(REAL / violence.PEOPLE_FILE)).predict(
            cv2.cvtColor(picture, cv2.COLOR_RGB2BGR), classes=[0], conf=s3d.YOLO_CONF, iou=s3d.YOLO_IOU,
            imgsz=s3d.YOLO_IMGSZ, device="cpu", verbose=False)[0].boxes.xyxy.numpy()
        found = real.find_people(picture)
        assert len(found) == len(original) > 0
        assert np.allclose(found, original, atol=2)


@needs_s3d
def test_the_app_and_the_middle_window_give_the_same_score(real, tmp_path):
    """On a video of exactly one window."""
    clip = make_video(tmp_path / "a.avi", 61 / 30, size=(640, 360))
    ours = []
    process(clip, lambda f: [], None,
            start_violence=lambda fps, total, send: ViolenceScan(real, fps, total, lambda s, f: ours.append(s)))
    [ours], middle = ours, violence.score_center(real, clip)
    assert ours.calibrated == pytest.approx(middle.calibrated, abs=1e-5)
    assert (ours.people, ours.offset) == (middle.people, middle.offset)


@needs_expc
def test_the_old_model_still_works_as_a_backup(tmp_path):
    old = violence.load_model("expC", REAL, alert=0.49306)
    assert sum(p.numel() for p in old.model.parameters()) == expc.PARAMETERS
    clip = make_video(tmp_path / "a.avi", 3, size=(640, 360))
    notebook = expc.extract_clip_rgb_and_flow_canonical(clip, "center", expc.SEED)
    raw, calibrated = s3d.calibrate_logit(old.logit(notebook["rgb_u8"], notebook["flow_fp16"]), expc.FROZEN_TEMPERATURE)
    score = violence.score_center(old, clip)
    assert (score.raw, score.calibrated) == pytest.approx((raw, calibrated), abs=1e-5)
    assert violence_scores.EXPC_RULES.alert == pytest.approx(s3d.calibrate_logit(np.log(0.492 / 0.508), 1.1525)[1], abs=1e-5)
