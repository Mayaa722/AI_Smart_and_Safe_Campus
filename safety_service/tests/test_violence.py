"""Violence on uploaded videos: sliding windows, borderline scores, people count, calibration and
the score script, with a fake model. The last tests use the real model and are skipped without it."""
import csv
import sys
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest
import torch

import jobs
import main
import violence
import violence_notebook as notebook
from config import Settings, settings
from video import process
from violence import Score, ViolenceScan, window_indices

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import violence_scores  # noqa: E402

TAU, MARGIN = 0.49306, 0.08
REAL = Settings.model_fields["violence_model_dir"].default
needs_model = pytest.mark.skipif(not (REAL / violence.MODEL_FILE).is_file() or not (REAL / violence.PEOPLE_FILE).is_file(),
                                 reason="violence model files are not on this computer")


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

    def __init__(self, scores=(0.1,), people=(0,)):
        self.scores, self.people, self.windows = scores, people, []

    def score_window(self, frames, keys):
        k = len(self.windows)
        self.windows.append((frames, keys))
        return Score(0.5, self.scores[k % len(self.scores)], self.people[k % len(self.people)], 1.0, [[5, 5, 50, 90]])


class FakeBackend:
    def __init__(self, clip):
        self.clip, self.statuses, self.detections = clip, [], []

    def download(self, upload_id, target):
        target.write_bytes(self.clip.read_bytes())

    def status(self, upload_id, **body):
        self.statuses.append(body)

    def detection(self, body):
        self.detections.append(body)


def job(clip, model, find=lambda frame: []):
    backend = FakeBackend(clip)
    outcome = jobs.run_job(str(uuid.uuid4()), 600, find, backend, violence=model, violence_min_score=TAU - MARGIN)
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
    assert window.tolist() == notebook.compute_adaptive_indices(20, 25).tolist()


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
    assert result.violence_windows == 4 and seen == [1.07, 3.07, 5.07, 6.03]
    for frames, keys in model.windows:
        assert len(frames) == 16 and frames[0].shape == (224, 224, 3)
        assert [k.shape for k in keys] == [(240, 320, 3)] * 3  # people are counted on full frames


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
    model = FakeViolence(scores=(0.90, TAU - MARGIN - 0.001, TAU - MARGIN + 0.001, TAU), people=(0, 4, 1, 3))
    outcome, backend = job(make_video(tmp_path / "a.avi", 8.1), model)
    assert outcome["status"] == "DONE" and outcome["result"].violence_windows == 4
    sent = [(d["event_type"], d["confidence"], d["video_offset_seconds"]) for d in backend.detections]
    assert sent == [("VIOLENCE", 0.9, 1.07), ("VIOLENCE", 0.41406, 5.07), ("VIOLENCE", 0.49306, 7.07)]
    assert [d["people_count"] for d in backend.detections] == [0, 1, 3]  # the backend applies the minimum
    assert all(d["source_type"] == "UPLOAD" and d["image_base64"] for d in backend.detections)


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


def test_the_service_gives_the_worker_the_borderline_limit(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(settings, "safety_service_key", "k")
    model = FakeViolence()
    monkeypatch.setattr(main.app.state, "find", lambda f: [], raising=False)
    monkeypatch.setattr(main.app.state, "violence", model, raising=False)
    with TestClient(main.app):
        worker = main.app.state.worker
        assert worker.violence is model
        assert worker.violence_min_score == pytest.approx(settings.violence_threshold - settings.violence_borderline_margin)


# ---------- calibration and the copied notebook code ----------

def test_calibrated_threshold_is_the_notebooks():
    assert round(violence.calibrated_tau(), 5) == 0.49306 == Settings.model_fields["violence_threshold"].default


@pytest.mark.parametrize("score, state", [
    (0.95, "Violence"), (TAU, "Violence"), (TAU - 0.0001, "Borderline, needs review"),
    (TAU - MARGIN, "Borderline, needs review"), (TAU - MARGIN - 0.0001, "No violence"), (0.0, "No violence")])
def test_final_state(score, state):
    assert violence.final_state(score, TAU, MARGIN) == state


def test_preprocessing_shapes_and_z_score():
    frames = [np.random.default_rng(n).integers(0, 255, (120, 160, 3), np.uint8) for n in range(16)]
    core = notebook._compute_flow_and_roi_from_16_rgb(frames)
    rgb, flow = notebook.prepare_model_tensors_canonical(core["rgb_u8"], core["flow_fp16"])
    assert rgb.shape == (1, 3, 16, 224, 224) and flow.shape == (1, 2, 16, 224, 224)
    for x in (rgb, flow):
        assert abs(float(x.mean())) < 1e-3 and abs(float(x.std()) - 1) < 1e-3
    again = notebook._compute_flow_and_roi_from_16_rgb(frames)
    assert (core["roi_cx"], core["roi_cy"]) == (again["roi_cx"], again["roi_cy"])  # fixed seed 42


def test_missing_model_files_stop_with_a_clear_message(tmp_path):
    with pytest.raises(SystemExit, match="Model not found"):
        violence.ViolenceModel(tmp_path)


def test_a_checkpoint_of_another_architecture_is_refused(tmp_path):
    (tmp_path / violence.PEOPLE_FILE).touch()
    torch.save({"model_state_dict": torch.nn.Linear(2, 2).state_dict()}, tmp_path / violence.MODEL_FILE)
    with pytest.raises(RuntimeError, match="Missing key"):
        violence.ViolenceModel(tmp_path)


# ---------- the script for comparing scores ----------

class ScriptModel(FakeViolence):
    def __init__(self, *_):
        super().__init__(scores=(0.2, 0.7), people=(8, 2))

    def score_center(self, path):
        if path.name == "broken.mp4":
            raise IOError("Cannot open video")
        return Score(0.45, 0.45, 7, 6.0, [], 1.5)


def test_score_script_prints_and_saves_the_table(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(violence_scores, "ViolenceModel", ScriptModel)
    make_video(tmp_path / "a.avi", 1)
    (tmp_path / "broken.mp4").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignored")
    violence_scores.main([str(tmp_path), "--csv", str(tmp_path / "out.csv")])
    printed = capsys.readouterr().out
    assert "Borderline, needs review (crowded)" in printed and "could not be read" in printed
    rows = list(csv.reader((tmp_path / "out.csv").open(encoding="utf-8-sig")))
    assert rows[0] == violence_scores.COLUMNS and len(rows) == 3
    assert rows[1] == ["a.avi", "0.4500", "0.4500", "7", "Borderline, needs review (crowded)", "UNKNOWN", "1.50"]


def test_score_script_windows_option_shows_the_highest_window(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(violence_scores, "ViolenceModel", ScriptModel)
    make_video(tmp_path / "a.avi", 4.1)
    violence_scores.main([str(tmp_path), "--windows"])
    line = capsys.readouterr().out.splitlines()[-1]
    assert "0.7000" in line and "Violence (crowded)" in line and line.split()[3] == "8"


def test_score_script_marks_videos_with_too_few_people(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(violence_scores, "ViolenceModel", lambda *_: FakeViolence(scores=(0.9,), people=(1,)))
    make_video(tmp_path / "a.avi", 1)
    violence_scores.main([str(tmp_path), "--windows"])
    assert "Violence (too few people, only logged)" in capsys.readouterr().out


def test_score_script_prefers_a_window_with_enough_people(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(violence_scores, "ViolenceModel", lambda *_: FakeViolence(scores=(0.9, 0.6), people=(1, 2)))
    make_video(tmp_path / "a.avi", 4.1)
    violence_scores.main([str(tmp_path), "--windows"])
    line = capsys.readouterr().out.splitlines()[-1]
    assert "0.6000" in line and "too few" not in line


def test_score_script_needs_a_folder_with_videos(tmp_path):
    with pytest.raises(SystemExit, match="No videos"):
        violence_scores.main([str(tmp_path)])
    with pytest.raises(SystemExit, match="Not a folder"):
        violence_scores.main([str(tmp_path / "missing")])


# ---------- the real model (skipped when its files are missing) ----------

@pytest.fixture(scope="module")
def real():
    return violence.ViolenceModel(REAL)


@needs_model
def test_real_checkpoint_matches_the_notebooks_architecture(real):
    assert sum(p.numel() for p in real.model.parameters()) == notebook.PARAMETERS  # loaded with strict=True


@needs_model
def test_real_openvino_scores_equal_pytorch(real):
    for seed in range(3):
        rng = np.random.default_rng(seed)
        rgb = rng.integers(0, 255, (3, 16, 112, 112), np.uint8)
        flow = rng.normal(0, 2, (2, 16, 224, 224)).astype(np.float16)
        with torch.no_grad():
            expected = real.model(*notebook.prepare_model_tensors_canonical(rgb, flow)).item()
        assert real.logit(rgb, flow) == pytest.approx(expected, abs=1e-4)


@needs_model
def test_our_window_gives_the_same_score_as_the_notebook(real, tmp_path):
    """On a video of exactly one window, our sliding window and the notebook's own function agree."""
    clip = make_video(tmp_path / "a.avi", 61 / 30, size=(640, 360))
    ours = []
    process(clip, lambda f: [], None,
            start_violence=lambda fps, total, send: ViolenceScan(real, fps, total, lambda s, f: ours.append(s)))
    theirs = real.score_center(clip)
    [ours] = ours
    # multi-threaded maths rounds differently in the 7th decimal
    assert (ours.raw, ours.calibrated) == pytest.approx((theirs.raw, theirs.calibrated), abs=1e-5)
    assert (ours.people, ours.offset) == (theirs.people, theirs.offset)
