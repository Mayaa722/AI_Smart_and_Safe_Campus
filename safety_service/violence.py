"""Violence detection: the MobileNetV4-MEAA model, the YOLO11n people count and groups, and sliding
windows over a long video. The models and preprocessing are Youssef's (violence_mnv4.py). The older models
stay as a backup: VIOLENCE_MODEL=s3d (violence_s3d.py) and VIOLENCE_MODEL=expC (violence_expc.py).

One window = 16 frames at 7.5 frames per second, about 2 seconds. A new window starts every 2 seconds.
The people count is only a number to show: a crowd is never an incident.
"""
import hashlib
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

import violence_mnv4 as mnv4
import violence_s3d as s3d
from video import draw_names

NUM_FRAMES, TARGET_FPS, FRAME_SIZE = 16, 7.5, 224
WINDOW_EVERY_SECONDS = 2.0
MNV4_FILE = Path("mnv4_meaa_openvino") / "mnv4_meaa.xml"
OPENVINO_FILE = Path("s3d_violence_openvino") / "s3d_violence.xml"
CHECKPOINT_FILE = "s3d_kinetics_violence_best.pth"
PEOPLE_FILE = "yolo11n.pt"
PEOPLE_OPENVINO = "yolo11n_openvino_model"  # the same model, about 2.5 times faster on the CPU
EXPC_FILE = "expC_ssl_rucf101_finetune_best.pth"
EXPC_PEOPLE_FILE = "yolov8n_spatial_gate_ultralytics2023_104fps.pt"
GROUP_COLOR, VIOLENT_COLOR = (248, 189, 56), (68, 68, 239)
NAME_COLOR = {False: (150, 90, 0), True: (30, 30, 190)}  # darker, so the white text is easy to read


@dataclass
class Score:
    raw: float
    calibrated: float
    people: int            # highest count of the checked frames
    people_median: float
    people_boxes: list     # of the evidence frame
    offset: float = 0.0    # seconds into the video of the evidence frame
    start: float = 0.0     # the window, in seconds
    end: float = 0.0
    people_close: bool = False                  # two people close together in one of the checked frames
    groups: list = field(default_factory=list)  # 3 or more people close together, in the evidence frame
    has_group: bool = False                     # such a group in any checked frame
    violent: bool = False                       # at or above the alert score


def need(*files: Path) -> None:
    for file in files:
        if not file.is_file():
            raise SystemExit(f"Model not found: {file} is missing. See the README (violence model).")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class S3DModel:
    """Full frame, RGB only. On the CPU through OpenVINO, on another device with PyTorch."""
    name = "s3d"
    # Youssef's functions for this model
    preprocess = staticmethod(s3d.preprocess_16_rgb_for_s3d)
    temperature = s3d.TEMPERATURE
    find_groups = staticmethod(s3d.detect_depth_aware_groups)
    without_calm_bystanders = staticmethod(s3d.without_calm_bystanders)
    people_frames = (0, 5, 10, 15)  # where people are counted, as in the notebook
    evidence = 10                   # the frame Security sees
    full_frames = (0, 5, 9, 10, 15)  # kept in full size. 9 shows who moves in frame 10

    def __init__(self, model_dir: Path, device: str = "cpu", alert: float = 0.53):
        self.device, self.alert = device, alert
        self.fast = self.model = None
        if device == "cpu":
            need(model_dir / OPENVINO_FILE, model_dir / PEOPLE_FILE)
            import openvino as ov
            self.fast = ov.Core().compile_model(str(model_dir / OPENVINO_FILE), "CPU")
        else:
            need(model_dir / CHECKPOINT_FILE, model_dir / PEOPLE_FILE)
            self.model = load_checkpoint(model_dir / CHECKPOINT_FILE).to(device)
        self._load_people(model_dir, device)

    def _load_people(self, model_dir: Path, device: str) -> None:
        # Without the export (scripts/export_violence_model.py) the original file is used: same people, slower.
        fast_people = device == "cpu" and (model_dir / PEOPLE_OPENVINO).is_dir()
        self.people_model = YOLO(str(model_dir / (PEOPLE_OPENVINO if fast_people else PEOPLE_FILE)), task="detect")
        self.people_device = "intel:cpu" if fast_people else "cpu"
        self.people_lock = threading.Lock()  # the windows and the people boxes count in different threads
        # The first picture is slow (the model is loaded then), so do it now, not during the first live fight.
        self.find_people(np.zeros((480, 640, 3), np.uint8))

    def logit(self, tensor: np.ndarray) -> float:
        if self.fast:
            return float(self.fast({"rgb": tensor})[0].reshape(-1)[0])
        return torch_logit(self.model, tensor, self.device)

    def find_people(self, frame_rgb) -> np.ndarray:
        with self.people_lock:
            found = self.people_model.predict(cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR), classes=[0],
                                              conf=s3d.YOLO_CONF, iou=s3d.YOLO_IOU, imgsz=s3d.YOLO_IMGSZ,
                                              device=self.people_device, verbose=False)[0]
            return found.boxes.xyxy.cpu().numpy().reshape(-1, 4)

    def people_in(self, frame_bgr) -> list:
        """(x1, y1, x2, y2, in_group) of each person in one frame, for the boxes on the playing video."""
        seen = self.find_groups(self.find_people(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)))
        grouped = {i for g in seen["groups"] for i in g["member_idxs"]}
        return [(*box, i in grouped) for i, box in enumerate(seen["boxes"].tolist())]

    def score_window(self, frames_rgb, full) -> Score:
        """frames_rgb: the 16 frames, any size. full: position in the window -> the frame in full size."""
        raw, calibrated = s3d.calibrate_logit(self.logit(self.preprocess(frames_rgb)), self.temperature)
        seen = {k: self.find_groups(self.find_people(full[k])) for k in self.people_frames}
        counts = [s["n_persons"] for s in seen.values()]
        shown, violent = seen[self.evidence], calibrated >= self.alert
        groups = shown["groups"]
        if violent:
            groups = [self.without_calm_bystanders(g, shown["boxes"], full[self.evidence], full[self.evidence - 1])
                      for g in groups]
        return Score(raw, calibrated, max(counts), float(np.median(counts)), shown["boxes"].tolist(),
                     people_close=any(s["has_close_pair"] for s in seen.values()), groups=groups,
                     has_group=any(s["groups"] for s in seen.values()), violent=violent)


class MNV4Model(S3DModel):
    """The model in use: MobileNetV4-MEAA, full frame, RGB only, on the CPU through OpenVINO. Its people counter
    is the one S3D uses: the package has the same YOLO11n weights."""
    name = "mnv4"
    preprocess = staticmethod(mnv4.preprocess)
    temperature = mnv4.TEMPERATURE
    find_groups = staticmethod(mnv4.find_groups)
    without_calm_bystanders = staticmethod(mnv4.without_calm_bystanders)

    def __init__(self, model_dir: Path, device: str = "cpu", alert: float = 0.69):
        if device != "cpu":
            raise SystemExit("The mnv4 model runs on the CPU here. Use --device cpu.")
        self.device, self.alert, self.model = device, alert, None
        file = model_dir / MNV4_FILE
        need(file, file.with_suffix(".bin"), model_dir / PEOPLE_FILE)
        for suffix, expected in mnv4.OPENVINO_SHA256.items():
            if sha256(file.with_suffix(suffix)) != expected:
                raise SystemExit(f"{file.with_suffix(suffix).name} is not the expected model file (wrong SHA-256).")
        import openvino as ov
        self.fast = ov.Core().compile_model(str(file), "CPU")
        self._load_people(model_dir, device)


def load_checkpoint(path: Path):
    """The original PyTorch model. Stops when the file is not the one that was measured."""
    import torch
    if sha256(path) != s3d.S3D_SHA256:
        raise SystemExit(f"{path.name} is not the expected model file (wrong SHA-256).")
    model = s3d.build_s3d_binary().eval()
    model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True)["model_state_dict"], strict=True)
    return model


def torch_logit(model, tensor: np.ndarray, device: str = "cpu") -> float:
    import torch
    with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.float16, enabled=device.startswith("cuda")):
        return float(model(torch.from_numpy(tensor).to(device)).float().reshape(-1)[0])


class ExpCModel:
    """The old model, unchanged: optical flow and a 112x112 crop. No groups, so people_close is always False."""
    name = "expC"
    people_frames = full_frames = (0, 8, 15)
    evidence = 8

    def __init__(self, model_dir: Path, device: str = "cpu", alert: float = 0.49306):
        import torch

        import violence_expc as expc
        need(model_dir / EXPC_FILE, model_dir / EXPC_PEOPLE_FILE)
        self.expc, self.torch, self.device, self.alert = expc, torch, torch.device(device), alert
        saved = torch.load(model_dir / EXPC_FILE, map_location=self.device, weights_only=True)
        self.model = expc.CorrectedFGN_v2(0.2).to(self.device).eval()
        self.model.load_state_dict(saved["model_state_dict"], strict=True)  # fails if the architecture differs
        self.fast = None
        if device == "cpu":
            import openvino as ov
            rgb, flow = torch.zeros(1, 3, 16, 224, 224), torch.zeros(1, 2, 16, 224, 224)
            self.fast = ov.Core().compile_model(ov.convert_model(torch.export.export(self.model, (rgb, flow))), "CPU")
        self.people_model = YOLO(str(model_dir / EXPC_PEOPLE_FILE))

    def logit(self, rgb_u8, flow_fp16) -> float:
        rgb, flow = self.expc.prepare_model_tensors_canonical(rgb_u8, flow_fp16, self.device)
        if self.fast:
            return float(self.fast([rgb.numpy(), flow.numpy()])[0][0])
        with self.torch.no_grad(), self.torch.amp.autocast("cuda", dtype=self.torch.float16,
                                                           enabled=self.device.type == "cuda"):
            return float(self.model(rgb, flow).float().item())

    def score_window(self, frames_rgb, full) -> Score:
        core = self.expc._compute_flow_and_roi_from_16_rgb(frames_rgb, seed=self.expc.SEED)
        logit = self.logit(core["rgb_u8"], core["flow_fp16"])
        raw, calibrated = s3d.calibrate_logit(logit, self.expc.FROZEN_TEMPERATURE)
        people = self.expc.detect_persons_3kf_cpu(self.people_model, [full[k] for k in self.people_frames])
        return Score(raw, calibrated, people["person_count_max"], people["person_count_median"], people["boxes_mid"],
                     violent=calibrated >= self.alert)


def load_model(name: str, model_dir: Path, device: str = "cpu", alert: float = 0.69):
    return {"mnv4": MNV4Model, "s3d": S3DModel, "expC": ExpCModel}[name](model_dir, device, alert)


# ---------- one window from the middle of a video, as in the notebooks ----------

def center_indices(total: int, fps: float) -> np.ndarray:
    stride = max(1.0, fps / TARGET_FPS)
    if total <= 1:
        return np.zeros(NUM_FRAMES, dtype=np.int64)
    start = max(0.0, (total - 1) - (NUM_FRAMES - 1) * stride) * 0.5
    return np.clip(np.rint(start + np.arange(NUM_FRAMES) * stride).astype(np.int64), 0, total - 1)


def score_center(model, path) -> Score:
    cap = cv2.VideoCapture(str(path))
    fps, total = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = fps if math.isfinite(fps) and 1.0 <= fps <= 240.0 else 30.0
    if total <= 0:  # count the frames first
        total = 0
        while cap.grab():
            total += 1
        cap.release()
        cap = cv2.VideoCapture(str(path))
    indices = center_indices(total, fps)
    start = 0
    if indices[0] > 120:  # jump close to the window, as the notebook does
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(indices[0]) - 15))
        start = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
        if start > indices[0]:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            start = 0
    wanted, frames = set(indices.tolist()), {}
    for n in range(start, int(indices[-1]) + 1):
        if not cap.grab():
            break
        if n in wanted:
            ok, frame = cap.retrieve()
            if ok:
                frames[n] = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    cap.release()
    if not frames:
        raise IOError("no frames could be read")
    window = [frames.get(int(i), frames[max(frames)]) for i in indices]
    score = model.score_window(window, {k: window[k] for k in model.full_frames})
    score.offset = round(int(indices[model.evidence]) / fps, 2)
    return score


# ---------- sliding windows ----------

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


def draw_people(frame_bgr, score: Score, confirmed: bool = False):
    """The people of each group with a line around them, or everybody when there is no group. Others get no box:
    counting boxes next to a fight are confusing. Red when the score is at the alert level. The name on each box says what it is."""
    out = frame_bgr.copy()
    line = max(2, round(3 * max(out.shape[:2]) / 1000))
    group_color = VIOLENT_COLOR if score.violent else GROUP_COLOR
    in_group = {i for g in score.groups for i in g["member_idxs"]}
    shown = [box for i, box in enumerate(score.people_boxes) if i in in_group or not in_group]
    for x1, y1, x2, y2 in shown:
        cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), group_color, line)
    for group in score.groups:
        cv2.polylines(out, [group["hull"]], True, group_color, line)
    name = "Violence" if confirmed else "Possible violence"
    draw_names(out, [(name, x1, y1, NAME_COLOR[score.violent]) for x1, y1, *_ in shown])
    return out


class _Window:
    def __init__(self, indices, full_frames):
        self.indices, self.needed, self.last = indices, set(indices.tolist()), int(indices[-1])
        self.full_numbers = {int(indices[k]) for k in full_frames}
        self.small, self.full = {}, {}

    def add(self, n, frame_bgr):
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        self.small[n] = cv2.resize(rgb, (FRAME_SIZE, FRAME_SIZE), interpolation=cv2.INTER_AREA)
        if n in self.full_numbers:
            self.full[n] = rgb


class ViolenceScan:
    """Receives every frame of one video and scores each window as soon as it is complete.
    on_window(score, evidence_frame_bgr) is called for every window.
    in_background: score in another thread. At most one window waits, so the scan never falls far behind."""

    def __init__(self, model, fps: float, total: int, on_window, in_background: bool = False):
        self.worker = ThreadPoolExecutor(max_workers=1) if in_background else None
        self.running = None
        self.model, self.fps, self.on_window = model, fps, on_window
        self.windows = window_indices(fps, total)
        self.upcoming = next(self.windows)
        self.open: list[_Window] = []
        self.scored = 0
        self.people_now = self.max_people = 0

    def add(self, n: int, frame_bgr) -> None:
        while self.upcoming is not None and self.upcoming[0] <= n:
            self.open.append(_Window(self.upcoming, self.model.full_frames))
            self.upcoming = next(self.windows, None)
        for window in self.open:
            if n in window.needed:
                window.add(n, frame_bgr)
        for window in [w for w in self.open if w.last <= n]:
            self._start(window)
            self.open.remove(window)

    def _start(self, window: _Window) -> None:
        self.wait()
        if self.worker:
            self.running = self.worker.submit(self._score, window)
        else:
            self._score(window)

    def wait(self) -> None:
        """Until the window in the background is reported. A problem in it is raised here."""
        running, self.running = self.running, None
        if running:
            running.result()

    def close(self) -> None:
        if self.worker:
            self.worker.shutdown(wait=True)

    def finish(self) -> None:
        """The video ended inside a window (wrong or unknown length): score it when at least half of
        its frames were read, or when it is the only one. Missing frames repeat the last one."""
        self.wait()
        for window in self.open:
            if window.small and (len(window.small) >= NUM_FRAMES // 2 or self.scored == 0):
                self._score(window)
        self.open = []

    def _score(self, window: _Window) -> None:
        if not window.small:
            return
        last_small = window.small[max(window.small)]
        last_full = window.full[max(window.full)] if window.full else last_small
        full = {k: window.full.get(int(window.indices[k]), last_full) for k in self.model.full_frames}
        score = self.model.score_window([window.small.get(int(i), last_small) for i in window.indices], full)
        score.offset = round(min(int(window.indices[self.model.evidence]), max(window.small)) / self.fps, 2)
        score.start = round(int(window.indices[0]) / self.fps, 2)
        score.end = round(max(window.small) / self.fps, 2)
        self.scored += 1
        self.people_now, self.max_people = score.people, max(self.max_people, score.people)
        self.on_window(score, cv2.cvtColor(full[self.model.evidence], cv2.COLOR_RGB2BGR))
