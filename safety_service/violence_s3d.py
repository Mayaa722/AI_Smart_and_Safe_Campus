"""Violence model S3D and its group logic, copied from Youssef's handoff (branch violence-and-crowd-changes):
- changes/BACKEND1_SAFETY_UPGRADE_PLAN.md, step 2: preprocessing, calibration and groups
- changes/notebooks/03_HEAD_TO_HEAD_32_VIDEO_DEPTH_AWARE_SUITE.ipynb: leaving calm bystanders out of a group
The numbers are his, please do not change them. What differs: the group function returns only
what the app uses, and the bystander function returns a new group instead of changing its input.
"""
import math
from collections import deque

import cv2
import numpy as np

S3D_SHA256 = "11c8c02f0ea9873a1b6703a95fd08d6c913415f9844c2d0e3f4a114fccaa4b4a"
YOLO_SHA256 = "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1"
TEMPERATURE = 1.341072
YOLO_CONF, YOLO_IOU, YOLO_IMGSZ = 0.25, 0.50, 640
MOTION_SIZE = (560, 340)      # the size in which the notebook measures movement
BYSTANDER_MOTION_RATIO = 0.35
MIN_PEAK_MOTION = 4.0

K400_MEAN = np.array([0.43216, 0.394666, 0.37645], dtype=np.float32).reshape(1, 3, 1, 1, 1)
K400_STD = np.array([0.22803, 0.22145, 0.216989], dtype=np.float32).reshape(1, 3, 1, 1, 1)


def build_s3d_binary(dropout: float = 0.3):
    import torch.nn as nn
    import torchvision.models.video as vm
    m = vm.s3d(weights=None)
    m.classifier = nn.Sequential(nn.Dropout(p=dropout), nn.Conv3d(1024, 1, kernel_size=1, stride=1, bias=True))
    return m


def preprocess_16_rgb_for_s3d(frames_rgb_16: list[np.ndarray]) -> np.ndarray:
    """Input: 16 RGB uint8 frames (any HxW). Output: float32 (1, 3, 16, 224, 224)."""
    assert len(frames_rgb_16) == 16
    resized = np.stack([cv2.resize(f, (224, 224), interpolation=cv2.INTER_AREA) for f in frames_rgb_16], axis=0)
    x = resized.transpose(3, 0, 1, 2)[None].astype(np.float32) / 255.0  # (1, 3, 16, 224, 224)
    return (x - K400_MEAN) / K400_STD


def calibrate_logit(logit: float, temperature: float = TEMPERATURE) -> tuple[float, float]:
    p_raw = float(1.0 / (1.0 + math.exp(-logit)))
    p_cal = float(1.0 / (1.0 + math.exp(-logit / temperature)))
    return p_raw, p_cal


def _box_iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    aa = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    ab = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (aa + ab - inter)


def _hull(boxes) -> np.ndarray:
    pts = []
    for b in boxes:
        pts.extend([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]])
    return cv2.convexHull(np.array(pts, dtype=np.float32))


def detect_depth_aware_groups(
    boxes: np.ndarray,
    eps_foot_h: float = 1.00,
    min_height_ratio: float = 0.55,
    vert_depth_weight: float = 1.30,
    min_group_size: int = 3,
    min_pack_density: float = 0.42,
    min_avg_degree: float = 1.60,
    close_h: float = 0.85,
) -> dict:
    """Finds tight groups of 3 or more people at the same depth. has_close_pair: two people close together."""
    n = len(boxes)
    if n < 2:
        return {"n_persons": n, "groups": [], "has_close_pair": False, "boxes": boxes}

    cx = 0.5 * (boxes[:, 0] + boxes[:, 2])
    y2 = boxes[:, 3]
    hs = np.maximum(10.0, boxes[:, 3] - boxes[:, 1])

    adj = [[] for _ in range(n)]
    has_close_pair = False
    for i in range(n):
        for j in range(i + 1, n):
            h_min, h_max = float(min(hs[i], hs[j])), float(max(hs[i], hs[j]))
            h_ratio = h_min / h_max
            iou = _box_iou(boxes[i], boxes[j])
            dx, dy = abs(float(cx[i] - cx[j])), abs(float(y2[i] - y2[j]))
            foot_dn = math.hypot(dx, vert_depth_weight * dy) / h_min

            if (h_ratio >= 0.48 and foot_dn <= close_h * 1.25) or (iou > 0.08 and h_ratio >= 0.48):
                has_close_pair = True

            if h_ratio >= min_height_ratio:
                if foot_dn <= eps_foot_h or (iou > 0.08 and dy <= 0.45 * h_max):
                    adj[i].append(j)
                    adj[j].append(i)

    raw_labels = [-1] * n
    cid = 0
    for i in range(n):
        if raw_labels[i] != -1 or len(adj[i]) + 1 < 3:
            continue
        q = deque([i])
        raw_labels[i] = cid
        while q:
            u = q.popleft()
            if len(adj[u]) + 1 >= 3:
                for v in adj[u]:
                    if raw_labels[v] == -1:
                        raw_labels[v] = cid
                        q.append(v)
        cid += 1

    valid_groups = []
    for c in range(cid):
        idxs = [i for i, label in enumerate(raw_labels) if label == c]
        if len(idxs) < min_group_size:
            continue
        area_sum = sum(max(1.0, float((boxes[i][2] - boxes[i][0]) * (boxes[i][3] - boxes[i][1]))) for i in idxs)
        hull = _hull(boxes[idxs])
        pack_density = area_sum / max(1.0, float(cv2.contourArea(hull)))
        avg_deg = float(np.mean([sum(1 for v in adj[i] if v in idxs) for i in idxs]))
        if pack_density >= min_pack_density and avg_deg >= min_avg_degree:
            valid_groups.append({"member_idxs": idxs, "size": len(idxs), "hull": hull.astype(np.int32),
                                 "center_x": 0.5 * float(boxes[idxs][:, 0].min() + boxes[idxs][:, 2].max())})

    valid_groups.sort(key=lambda g: (g["center_x"], -g["size"]))
    return {"n_persons": n, "groups": valid_groups, "has_close_pair": has_close_pair, "boxes": boxes}


def without_calm_bystanders(group: dict, boxes: np.ndarray, frame_rgb: np.ndarray, earlier_rgb: np.ndarray) -> dict:
    """Leaves people out of a violent group who hardly move and do not touch anyone who moves.
    Groups of 3 stay as they are."""
    members = group["member_idxs"]
    if len(members) <= 3:
        return group
    height, width = frame_rgb.shape[:2]
    gray = [cv2.cvtColor(cv2.resize(f, MOTION_SIZE, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
            for f in (frame_rgb, earlier_rgb)]
    diff_gray = cv2.absdiff(*gray)
    W, H = MOTION_SIZE
    energies = {}
    for i in members:
        x1, y1 = max(0, int(boxes[i][0] * W / width)), max(0, int(boxes[i][1] * H / height))
        x2, y2 = min(W, int(boxes[i][2] * W / width)), min(H, int(boxes[i][3] * H / height))
        energies[i] = float(diff_gray[y1:y2, x1:x2].mean()) if x2 > x1 and y2 > y1 else 0.0
    peak_e = max(energies.values())
    if peak_e < MIN_PEAK_MOTION:
        return group
    active_core = [i for i in members if energies[i] >= BYSTANDER_MOTION_RATIO * peak_e]
    if len(active_core) < 2:
        return group
    kept = [i for i in members
            if i in active_core or any(_box_iou(boxes[i], boxes[a]) > 0.08 for a in active_core)]
    if len(kept) == len(members):
        return group
    return {**group, "member_idxs": kept, "size": len(kept), "hull": _hull(boxes[kept]).astype(np.int32)}
