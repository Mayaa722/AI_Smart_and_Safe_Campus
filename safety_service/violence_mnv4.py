"""Violence model MobileNetV4-MEAA and its group logic, copied from Youssef's package CrowdViolenceModel_Final
(1 January 2027, crowd_violence_pipeline.py). The numbers are his, please do not change them.
What differs: the functions return the same things as in violence_s3d.py, so the app can use either model.
"""
import math
from collections import deque

import cv2
import numpy as np

from violence_s3d import _box_iou, _hull

OPENVINO_SHA256 = {".xml": "7e5e0925f40fff67f1f186a05648477d5eee5e61f78e11d8d205096fdb4d017a",
                   ".bin": "4b3fe79a31958884f5df45f59efad9daadf72915e322c08ddf9107b3601629c3"}
TEMPERATURE = 1.141352
BYSTANDER_MOTION_RATIO = 0.35

# ImageNet numbers, not the Kinetics numbers of S3D
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1, 1)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1, 1)


def preprocess(frames_rgb_16: list[np.ndarray]) -> np.ndarray:
    """Input: 16 RGB uint8 frames (any HxW). Output: float32 (1, 3, 16, 224, 224)."""
    assert len(frames_rgb_16) == 16
    resized = np.stack([cv2.resize(f, (224, 224), interpolation=cv2.INTER_AREA) for f in frames_rgb_16], axis=0)
    x = resized.transpose(3, 0, 1, 2)[None].astype(np.float32) / 255.0
    return (x - MEAN) / STD


def find_groups(
    boxes: np.ndarray,
    eps_foot_h: float = 1.00,
    min_height_ratio: float = 0.55,
    vert_depth_weight: float = 1.30,
    min_group_size: int = 3,
    min_pack_density: float = 0.42,
    min_avg_degree: float = 1.60,
) -> dict:
    """Finds groups of 3 or more people of about the same size who stand close. has_close_pair: two people close."""
    n = len(boxes)
    if n < 2:
        return {"n_persons": n, "groups": [], "has_close_pair": False, "boxes": boxes}
    cx, y2 = 0.5 * (boxes[:, 0] + boxes[:, 2]), boxes[:, 3]
    hs = np.maximum(10.0, boxes[:, 3] - boxes[:, 1])

    adj = [[] for _ in range(n)]
    has_close_pair = False
    for i in range(n):
        for j in range(i + 1, n):
            h_min, h_max = float(min(hs[i], hs[j])), float(max(hs[i], hs[j]))
            if h_min / h_max < min_height_ratio:
                continue
            iou = _box_iou(boxes[i], boxes[j])
            dx, dy = abs(float(cx[i] - cx[j])), abs(float(y2[i] - y2[j])) * vert_depth_weight
            dist_h = math.hypot(dx, dy) / h_max
            if dist_h <= 0.85 or iou >= 0.05:
                has_close_pair = True
            if dist_h <= eps_foot_h or iou >= 0.08:
                adj[i].append(j)
                adj[j].append(i)

    visited, groups = [False] * n, []
    for i in range(n):
        if visited[i]:
            continue
        members, q = [], deque([i])
        visited[i] = True
        while q:
            u = q.popleft()
            members.append(u)
            for v in adj[u]:
                if not visited[v]:
                    visited[v] = True
                    q.append(v)
        k = len(members)
        if k < min_group_size:
            continue
        edges = sum(len(adj[u]) for u in members) / 2.0
        if 2.0 * edges / k >= min_avg_degree and edges / (k * (k - 1) / 2.0) >= min_pack_density:
            groups.append({"member_idxs": members, "size": k, "hull": _hull(boxes[members]).astype(np.int32)})
    return {"n_persons": n, "groups": groups, "has_close_pair": has_close_pair, "boxes": boxes}


def without_calm_bystanders(group: dict, boxes: np.ndarray, frame_rgb: np.ndarray, earlier_rgb: np.ndarray) -> dict:
    """Leaves people out of a violent group who move much less than the person who moves most in the picture."""
    height, width = frame_rgb.shape[:2]
    diff = cv2.absdiff(*(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in (frame_rgb, earlier_rgb)))
    energies = []
    for box in boxes:
        x1, y1 = min(width - 1, max(0, int(box[0]))), min(height - 1, max(0, int(box[1])))
        x2, y2 = min(width, max(x1 + 1, int(box[2]))), min(height, max(y1 + 1, int(box[3])))
        energies.append(float(diff[y1:y2, x1:x2].mean()))
    peak = max(energies)
    kept = [i for i in group["member_idxs"] if peak > 1e-4 and energies[i] / peak >= BYSTANDER_MOTION_RATIO]
    if not kept or len(kept) == group["size"]:
        return group
    return {**group, "member_idxs": kept, "size": len(kept), "hull": _hull(boxes[kept]).astype(np.int32)}
