"""Violence detection on uploaded videos (step 2D): Exp C and the YOLOv8n people count.

The model and preprocessing are Youssef's (violence_notebook.py). This file adds what an app needs
and the notebook does not have: sliding windows over a long video. See "Guesses to check" in the README.

One window = 16 frames at 7.5 frames per second, about 2 seconds. A new window starts every 2 seconds.
The people count is only a number to show: a crowd is never an incident.
"""
import math
from dataclasses import dataclass
from itertools import count
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO

import violence_notebook as notebook
from violence_notebook import NUM_FRAMES, RAW_SIZE, SEED, TARGET_FPS

MODEL_FILE = "expC_ssl_rucf101_finetune_best.pth"
PEOPLE_FILE = "yolov8n_spatial_gate_ultralytics2023_104fps.pt"
WINDOW_EVERY_SECONDS = 2.0
KEY_FRAMES = (0, NUM_FRAMES // 2, NUM_FRAMES - 1)  # the 3 frames where people are counted
MIDDLE = NUM_FRAMES // 2
PERSON_COLOR = (169, 217, 56)

VIOLENCE, BORDERLINE, NO_VIOLENCE = "Violence", "Borderline, needs review", "No violence"


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def calibrated_tau() -> float:
    """The notebook's raw threshold 0.4920 after temperature scaling: 0.49306."""
    tau = notebook.FROZEN_TAU_RAW
    return sigmoid(math.log(tau / (1.0 - tau)) / notebook.FROZEN_TEMPERATURE)


def final_state(score: float, threshold: float, margin: float) -> str:
    if score >= threshold:
        return VIOLENCE
    return BORDERLINE if score >= threshold - margin else NO_VIOLENCE


@dataclass
class Score:
    raw: float
    calibrated: float
    people: int            # highest count of the 3 key frames
    people_median: float
    people_boxes: list     # of the middle frame
    offset: float = 0.0    # seconds into the video of the middle frame


class ViolenceModel:
    def __init__(self, model_dir: Path, device: str = "cpu"):
        for name in (MODEL_FILE, PEOPLE_FILE):
            if not (model_dir / name).is_file():
                raise SystemExit(f"Model not found: {model_dir / name} is missing. See the README (violence model).")
        self.device = torch.device(device)
        saved = torch.load(model_dir / MODEL_FILE, map_location=self.device, weights_only=True)
        self.model = notebook.CorrectedFGN_v2(0.2).to(self.device).eval()
        self.model.load_state_dict(saved["model_state_dict"], strict=True)  # fails if the architecture differs
        self.fast = self._compile() if self.device.type == "cpu" else None
        self.people_model = YOLO(str(model_dir / PEOPLE_FILE))

    def _compile(self):
        """The same model and weights in OpenVINO: about 5 times faster on the CPU, same scores."""
        import openvino as ov
        rgb, flow = torch.zeros(1, 3, 16, 224, 224), torch.zeros(1, 2, 16, 224, 224)
        return ov.Core().compile_model(ov.convert_model(torch.export.export(self.model, (rgb, flow))), "CPU")

    @torch.no_grad()
    def logit(self, rgb_u8, flow_fp16) -> float:
        rgb, flow = notebook.prepare_model_tensors_canonical(rgb_u8, flow_fp16, self.device)
        if self.fast:
            return float(self.fast([rgb.numpy(), flow.numpy()])[0][0])
        with torch.amp.autocast("cuda", dtype=torch.float16, enabled=self.device.type == "cuda"):  # as the notebook
            return float(self.model(rgb, flow).float().item())

    def score(self, rgb_u8, flow_fp16, key_frames_rgb) -> Score:
        logit = self.logit(rgb_u8, flow_fp16)
        people = notebook.detect_persons_3kf_cpu(self.people_model, key_frames_rgb)
        return Score(sigmoid(logit), sigmoid(logit / notebook.FROZEN_TEMPERATURE), people["person_count_max"],
                     people["person_count_median"], people["boxes_mid"])

    def score_window(self, frames_224, key_frames_rgb) -> Score:
        """One sliding window. The frames are already 224x224, so the notebook's resize changes nothing."""
        core = notebook._compute_flow_and_roi_from_16_rgb(frames_224, seed=SEED)
        return self.score(core["rgb_u8"], core["flow_fp16"], key_frames_rgb)

    def score_center(self, path) -> Score:
        """Exactly what the notebook does: one window from the middle of the video."""
        clip = notebook.extract_clip_rgb_and_flow_canonical(path, "center", SEED, keep_orig_frames=True)
        frames = clip["frames_rgb_orig"]
        score = self.score(clip["rgb_u8"], clip["flow_fp16"], [frames[k] for k in KEY_FRAMES])
        score.offset = round(clip["sampled_indices"][MIDDLE] / max(1.0, clip["nominal_fps"]), 2)
        return score


def window_indices(fps: float, total: int):
    """The 16 frame numbers of each window. A last window ends on the last frame, so the end of the
    video is checked too. A video shorter than one window repeats its last frame, as in the notebook."""
    stride = max(1.0, fps / TARGET_FPS)
    span = (NUM_FRAMES - 1) * stride
    every = WINDOW_EVERY_SECONDS * fps

    def frames(start):
        numbers = np.rint(start + np.arange(NUM_FRAMES) * stride).astype(int)
        return np.clip(numbers, 0, total - 1) if total > 0 else numbers

    if total <= 0:  # length unknown: go on until the video ends
        yield from (frames(k * every) for k in count())
        return
    end = -1.0
    for k in count():
        if k and k * every + span > total - 1:
            break
        yield frames(k * every)
        end = k * every + span
    if end < total - 1 - stride:
        yield frames(total - 1 - span)


def draw_people(frame_bgr, boxes):
    out = frame_bgr.copy()
    line = max(2, round(3 * max(out.shape[:2]) / 1000))
    for x1, y1, x2, y2 in boxes:
        cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), PERSON_COLOR, line)
    return out


class _Window:
    def __init__(self, indices):
        self.indices, self.needed, self.last = indices, set(indices.tolist()), int(indices[-1])
        self.key_numbers = {int(indices[k]) for k in KEY_FRAMES}
        self.small, self.keys = {}, {}

    def add(self, n, frame_bgr):
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        self.small[n] = cv2.resize(rgb, (RAW_SIZE, RAW_SIZE), interpolation=cv2.INTER_AREA)
        if n in self.key_numbers:
            self.keys[n] = rgb


class ViolenceScan:
    """Receives every frame of one video and scores each window as soon as it is complete.
    on_window(score, middle_frame_bgr) is called for every window."""

    def __init__(self, model, fps: float, total: int, on_window):
        self.model, self.fps, self.on_window = model, fps, on_window
        self.windows = window_indices(fps, total)
        self.upcoming = next(self.windows)
        self.open: list[_Window] = []
        self.scored = 0
        self.people_now = self.max_people = 0

    def add(self, n: int, frame_bgr) -> None:
        while self.upcoming is not None and self.upcoming[0] <= n:
            self.open.append(_Window(self.upcoming))
            self.upcoming = next(self.windows, None)
        for window in self.open:
            if n in window.needed:
                window.add(n, frame_bgr)
        for window in [w for w in self.open if w.last <= n]:
            self._score(window)
            self.open.remove(window)

    def finish(self) -> None:
        """The video ended inside a window (wrong or unknown length): score it when at least half of
        its frames were read, or when it is the only one. Missing frames repeat the last one."""
        for window in self.open:
            if window.small and (len(window.small) >= NUM_FRAMES // 2 or self.scored == 0):
                self._score(window)
        self.open = []

    def _score(self, window: _Window) -> None:
        if not window.small:
            return
        last_small = window.small[max(window.small)]
        last_key = window.keys[max(window.keys)] if window.keys else last_small
        keys = [window.keys.get(int(window.indices[k]), last_key) for k in KEY_FRAMES]
        score = self.model.score_window([window.small.get(int(i), last_small) for i in window.indices], keys)
        score.offset = round(min(int(window.indices[MIDDLE]), max(window.small)) / self.fps, 2)
        self.scored += 1
        self.people_now, self.max_people = score.people, max(self.max_people, score.people)
        self.on_window(score, cv2.cvtColor(keys[1], cv2.COLOR_RGB2BGR))
