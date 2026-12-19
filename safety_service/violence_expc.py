"""BACKUP, only used with VIOLENCE_MODEL=expC. Violence model Exp C and its preprocessing, copied from the research notebook
Final_Notebook/00_SMART_CAMPUS_COMPLETE_RESEARCH_EXECUTED.ipynb (branch violence-and-crowd),
chapters 7, 8, 17, 22 and 23. The code is copied exactly, so please do not tidy it.

Only two things differ from the notebook:
- DEVICE is the CPU here (the notebook used a GPU).
- detect_persons_3kf_cpu() gets the YOLO model as an argument instead of a global variable.
"""
import math
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

DEVICE = torch.device("cpu")
SEED = 42
NUM_FRAMES = 16
TARGET_FPS = 7.5
RAW_SIZE = 224
ROI_SIZE = 112
NET_SIZE = 224
ROI_NUM_SAMPLES = 10
FLOW_SAFETY_CLIP = 500.0
STD_EPS = 1e-6
FARNEBACK_PARAMS = dict(pyr_scale=0.5, levels=3, winsize=15, iterations=3, poly_n=5, poly_sigma=1.2, flags=0)
UNCERTAIN_MARGIN = 0.08

# Calibration of expC_ssl_rucf101_finetune (chapter 17)
FROZEN_TAU_RAW = 0.4920
FROZEN_TEMPERATURE = 1.1525
PARAMETERS = 274_449


def compute_adaptive_indices(total_frames: int, source_fps: float, window_position: str = "center") -> np.ndarray:
    fps = float(source_fps) if (source_fps and math.isfinite(source_fps) and 1.0 <= source_fps <= 240.0) else 30.0
    stride = max(1.0, fps / float(TARGET_FPS))
    if total_frames <= 1:
        return np.zeros(NUM_FRAMES, dtype=np.int64)
    max_start = max(0.0, (total_frames - 1) - (NUM_FRAMES - 1) * stride)
    frac = 0.15 if window_position == "early" else (0.85 if window_position == "late" else 0.50)
    start = max_start * frac
    return np.clip(np.rint(start + np.arange(NUM_FRAMES, dtype=np.float64) * stride).astype(np.int64), 0, total_frames - 1)


def _compute_flow_and_roi_from_16_rgb(frames_rgb: list[np.ndarray], seed: int = SEED, fp16_flow: bool = True) -> dict:
    assert len(frames_rgb) == NUM_FRAMES
    t0 = time.perf_counter()
    rgb_224 = np.stack([cv2.resize(f, (RAW_SIZE, RAW_SIZE), interpolation=cv2.INTER_AREA) for f in frames_rgb], axis=0).astype(np.uint8)
    grays = [cv2.cvtColor(rgb_224[t], cv2.COLOR_RGB2GRAY) for t in range(NUM_FRAMES)]
    t1 = time.perf_counter()
    fls = [cv2.calcOpticalFlowFarneback(grays[t], grays[t + 1], None, **FARNEBACK_PARAMS) for t in range(NUM_FRAMES - 1)]
    fls.append(fls[-1].copy())
    fl_raw = np.stack(fls, axis=0).astype(np.float32)
    fl_den = np.clip(
        np.nan_to_num((fl_raw.astype(np.float64) - fl_raw.mean(axis=(1, 2), dtype=np.float64, keepdims=True)).astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0),
        -FLOW_SAFETY_CLIP, FLOW_SAFETY_CLIP,
    )
    t2 = time.perf_counter()
    mmap = np.sqrt(np.sum(fl_den.astype(np.float64) ** 2, axis=-1)).sum(axis=0)
    mthr = np.where(mmap >= mmap.mean(), mmap, 0.0)
    xp, yp = mthr.sum(axis=0), mthr.sum(axis=1)
    x_pdf = (xp / xp.sum()) if xp.sum() > 1e-12 else np.full(RAW_SIZE, 1.0 / RAW_SIZE)
    y_pdf = (yp / yp.sum()) if yp.sum() > 1e-12 else np.full(RAW_SIZE, 1.0 / RAW_SIZE)
    rng = np.random.default_rng(seed)
    half = ROI_SIZE // 2
    cx = int(np.clip(int(np.rint(rng.choice(RAW_SIZE, ROI_NUM_SAMPLES, p=x_pdf).mean())), half, RAW_SIZE - half))
    cy = int(np.clip(int(np.rint(rng.choice(RAW_SIZE, ROI_NUM_SAMPLES, p=y_pdf).mean())), half, RAW_SIZE - half))
    rgb_roi_u8 = np.ascontiguousarray(rgb_224[:, cy - half : cy + half, cx - half : cx + half, :].transpose(3, 0, 1, 2))
    flow_cthw = np.ascontiguousarray(fl_den.transpose(3, 0, 1, 2))
    t3 = time.perf_counter()
    return {
        "rgb_u8": rgb_roi_u8,
        "flow_fp16": flow_cthw.astype(np.float16) if fp16_flow else flow_cthw,
        "flow_f32": flow_cthw,
        "rgb_224": rgb_224,
        "motion_map": mmap.astype(np.float32),
        "roi_cx": cx,
        "roi_cy": cy,
        "timing_rgb_ms": (t1 - t0) * 1000.0,
        "timing_flow_ms": (t2 - t1) * 1000.0,
        "timing_roi_ms": (t3 - t2) * 1000.0,
    }


def extract_clip_rgb_and_flow_canonical(video_path: str | Path, window_position: str = "center", seed: int = SEED, keep_orig_frames: bool = False) -> dict:
    t_d0 = time.perf_counter()
    vp = str(video_path)
    cap = cv2.VideoCapture(vp)
    if not cap.isOpened():
        cap.release()
        raise IOError(f"Cannot open video: {vp}")
    fps_raw = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    fps = fps_raw if (1.0 <= fps_raw <= 240.0 and math.isfinite(fps_raw)) else 30.0
    n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if n_frames <= 0:
        all_rgb = []
        while True:
            ok, fr = cap.read()
            if not ok or fr is None:
                break
            all_rgb.append(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
        cap.release()
        if not all_rgb:
            raise IOError(f"0 frames decoded: {vp}")
        n_frames = len(all_rgb)
        idxs = compute_adaptive_indices(n_frames, fps, window_position)
        frames = [all_rgb[int(i)] for i in idxs]
        ts_span_sec = float((idxs[-1] - idxs[0]) / fps)
    else:
        idxs = compute_adaptive_indices(n_frames, fps, window_position)
        needed = set(int(i) for i in idxs)
        min_i, max_i = int(idxs.min()), int(idxs.max())
        start_pos = 0
        if min_i > 120:
            cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, min_i - 15))
            start_pos = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
            if start_pos > min_i:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0); start_pos = 0
        grabbed, gms = {}, {}
        for fi in range(start_pos, max_i + 1):
            if not cap.grab():
                break
            if fi in needed:
                ms = float(cap.get(cv2.CAP_PROP_POS_MSEC))
                ok, fr = cap.retrieve()
                if ok and fr is not None and fr.size > 0:
                    grabbed[fi] = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
                    gms[fi] = ms
        cap.release()
        if not grabbed:
            raise IOError(f"No requested frames decoded: {vp}")
        fb = grabbed[max(grabbed.keys())]
        frames = [grabbed.get(int(i), fb) for i in idxs]
        ts_vals = [gms[int(i)] for i in idxs if int(i) in gms]
        ts_span_sec = float((ts_vals[-1] - ts_vals[0]) / 1000.0) if len(ts_vals) >= 2 and ts_vals[-1] > ts_vals[0] else float((idxs[-1] - idxs[0]) / fps)
    t_d1 = time.perf_counter()
    core = _compute_flow_and_roi_from_16_rgb(frames, seed=seed, fp16_flow=True)
    out = {
        "rgb_u8": core["rgb_u8"],
        "flow_fp16": core["flow_fp16"],
        "roi_cx": core["roi_cx"],
        "roi_cy": core["roi_cy"],
        "sampled_indices": idxs.tolist(),
        "total_frames": int(n_frames),
        "nominal_fps": round(fps, 3),
        "ts_span_sec": round(ts_span_sec, 4),
        "timing_decode_ms": (t_d1 - t_d0) * 1000.0,
        "timing_rgb_ms": core["timing_rgb_ms"],
        "timing_flow_ms": core["timing_flow_ms"],
        "timing_roi_ms": core["timing_roi_ms"],
    }
    if keep_orig_frames:
        out["frames_rgb_orig"] = frames
        out["rgb_224"] = core["rgb_224"]
        out["motion_map"] = core["motion_map"]
        out["flow_f32"] = core["flow_f32"]
    return out


def standardize_clip_zscore(x: torch.Tensor, eps: float = STD_EPS) -> torch.Tensor:
    mu = x.mean(dim=(1, 2, 3, 4), keepdim=True)
    sd = x.std(dim=(1, 2, 3, 4), unbiased=False, keepdim=True)
    safe = torch.where(sd <= eps, torch.ones_like(sd), sd)
    return torch.where(sd <= eps, torch.zeros_like(x), (x - mu) / safe)


def prepare_model_tensors_canonical(rgb_u8: np.ndarray | torch.Tensor, flow_fp16: np.ndarray | torch.Tensor, device: torch.device = DEVICE):
    rt = torch.from_numpy(rgb_u8) if isinstance(rgb_u8, np.ndarray) else rgb_u8
    ft = torch.from_numpy(flow_fp16) if isinstance(flow_fp16, np.ndarray) else flow_fp16
    if rt.ndim == 4: rt = rt.unsqueeze(0)
    if ft.ndim == 4: ft = ft.unsqueeze(0)
    rgb = rt.to(device, non_blocking=True).float() / 255.0
    B, C, T, H, W = rgb.shape
    rgb = F.interpolate(rgb.transpose(1, 2).reshape(B * T, C, H, W), size=(NET_SIZE, NET_SIZE), mode="bicubic", align_corners=False).clamp(0.0, 1.0)
    rgb = rgb.reshape(B, T, C, NET_SIZE, NET_SIZE).transpose(1, 2).contiguous()
    flow = ft.to(device, non_blocking=True).float()
    return standardize_clip_zscore(rgb), standardize_clip_zscore(flow)


def make_fgn_branch_v2(c_in: int, gated: bool, dropout: float = 0.2, use_bn: bool = True) -> nn.Sequential:
    layers = []
    for i, (ci, co) in enumerate([(c_in, 16), (16, 16), (16, 32), (32, 32)]):
        act = (lambda: nn.Sigmoid()) if (gated and i == 3) else (lambda: nn.ReLU(inplace=True))
        drop = [nn.Dropout3d(dropout)] if (dropout > 0 and i < 2) else []
        bn1 = [nn.BatchNorm3d(co)] if use_bn else []
        bn2 = [nn.BatchNorm3d(co)] if use_bn else []
        layers += [nn.Conv3d(ci, co, (1, 3, 3), padding="same")] + bn1 + [act()] + drop
        layers += [nn.Conv3d(co, co, (3, 1, 1), padding="same")] + bn2 + [act(), nn.MaxPool3d((1, 2, 2))] + drop
    return nn.Sequential(*layers)


def make_fgn_merge_v2(use_bn: bool = True) -> nn.Sequential:
    layers = [nn.MaxPool3d((8, 1, 1))]
    for i, (ci, co) in enumerate([(32, 64), (64, 64), (64, 128)]):
        bn1 = [nn.BatchNorm3d(co)] if use_bn else []
        bn2 = [nn.BatchNorm3d(co)] if use_bn else []
        layers += [nn.Conv3d(ci, co, (1, 3, 3), padding="same")] + bn1 + [nn.ReLU(inplace=True)]
        layers += [nn.Conv3d(co, co, (3, 1, 1), padding="same")] + bn2 + [nn.ReLU(inplace=True)]
        if i < 2:
            layers.append(nn.MaxPool3d((1, 2, 2)))
    return nn.Sequential(*layers)


class CorrectedFGN_v2(nn.Module):
    """Derived Phase 2 FGN (274,449 params; Conv3d -> BN -> Act; bounded [0,1] Sigmoid flow gate)."""
    def __init__(self, dropout: float = 0.2):
        super().__init__()
        self.rgb_branch = make_fgn_branch_v2(3, gated=False, dropout=dropout, use_bn=True)
        self.flow_branch = make_fgn_branch_v2(2, gated=True, dropout=dropout, use_bn=True)
        self.merge = make_fgn_merge_v2(use_bn=True)
        self.pool = nn.MaxPool3d((2, 3, 3))
        self.head = nn.Sequential(
            nn.Linear(128, 128), nn.ReLU(inplace=True), nn.Dropout(dropout),
            nn.Linear(128, 32), nn.ReLU(inplace=True), nn.Dropout(dropout),
            nn.Linear(32, 1),
        )

    def forward(self, rgb: torch.Tensor, flow: torch.Tensor) -> torch.Tensor:
        return self.head(self.pool(self.merge(self.flow_branch(flow) * self.rgb_branch(rgb))).flatten(1)).squeeze(1)


def detect_persons_3kf_cpu(yolo_detector, frames_rgb_or_bgr: list[np.ndarray], conf: float = 0.25, input_is_rgb: bool = True) -> dict:
    k_idxs = [0, len(frames_rgb_or_bgr) // 2, len(frames_rgb_or_bgr) - 1]
    counts, boxes_mid = [], []
    for pos_i, ki in enumerate(k_idxs):
        fr = frames_rgb_or_bgr[ki]
        bgr = cv2.cvtColor(fr, cv2.COLOR_RGB2BGR) if input_is_rgb else fr
        res = yolo_detector.predict(bgr, classes=[0], conf=conf, verbose=False, device="cpu")[0]
        counts.append(int(len(res.boxes)))
        if pos_i == 1 and len(res.boxes) > 0:
            boxes_mid = res.boxes.xyxy.cpu().numpy().tolist()
    return {"counts_3kf": counts, "person_count_max": int(max(counts)), "person_count_median": float(np.median(counts)), "boxes_mid": boxes_mid}


def fuse_four_state_campus(prob_cal: float, tau_cal: float, person_count_median: float, person_count_max: int, crowd_min: int = 6, margin: float = UNCERTAIN_MARGIN) -> dict:
    if not math.isfinite(prob_cal):
        return {"state": "UNKNOWN", "reason": "nonfinite_score", "stage1_fallback": True, "needs_human_review": True}
    fallback = (person_count_max == 0)
    is_crowd = (person_count_median >= crowd_min)
    if abs(prob_cal - tau_cal) < margin:
        return {"state": "UNKNOWN", "reason": "borderline_violence_uncertainty", "stage1_fallback": fallback, "needs_human_review": True}
    violent = (prob_cal >= tau_cal + margin)
    if violent:
        st = "LVG" if is_crowd else "F"
    else:
        st = "LPG" if is_crowd else "N"
    return {
        "state": st,
        "reason": "stage1_zero_person_fallback_stage2_verified" if fallback else "nominal",
        "stage1_fallback": fallback,
        "needs_human_review": violent,
    }
