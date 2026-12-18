# `Backend1_Safety` — Complete Model & Pipeline Upgrade Plan (`Exp C + Flow` → `S3D RGB-Only + Depth-Aware 3+ Multi-Group`)

**Target Repository:** `https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git` — Branch **`Backend1_Safety`**  
**Package Contents:**
- `models/s3d_kinetics_violence_best.pth` (`31.9 MB`, `8.32M` params, `weights_only=True` & `strict=True` verified)
- `models/yolo11n.pt` (`5.4 MB`, shared with `SmartCampus-Person-Identification`)
- `models/MODEL_SHA256_AND_SPEC.json` (checksums, constants, and 4-clip golden reference scores)
- `notebooks/00_NEW_ARCHITECTURE_REVISED_COMPLETE.ipynb` (full training, calibration, and 4-benchmark evaluation)
- `notebooks/03_HEAD_TO_HEAD_32_VIDEO_DEPTH_AWARE_SUITE.ipynb` (32-video depth-aware multi-group verification)
- `results_and_docs/` (comparison CSVs, full Old-vs-New charts, and summary report)

---

## 1. Why We Replaced `Exp C` (`CorrectedFGN_v2 + Optical Flow`)

In the previous `Backend1_Safety` test, `Exp C` flagged **30/50 fire videos** (scores up to `0.985`), **`69.5%`** of unseen fast sports/running/dancing clips, **`66.5%`** of `RLVS-399` NonFights, and peaceful crowds as violent because:
1. Farnebäck optical flow fires on chaotic flames, running, sports, and moving crowds.
2. The `112×112` motion-ROI crop zoomed into one noisy patch and lost scene context.
3. Fixed global `person_count >= 6` grouped scattered restaurant tables / walkers into fake crowds and pulled far-away background bystanders into violent groups.

### Verified Improvement (Strictly Unseen Benchmarks)

| Unseen Benchmark | OLD `Exp C` (`FGN + Flow`) | **NEW `S3D` (RGB-Only + Depth-Aware 3+ Multi-Group)** |
|---|---:|---:|
| **`RWF-400` Official Test — Accuracy / ROC-AUC** | `80.75%` / `0.8889` | **`87.75%` / `0.9289`** (`+7.0 pp` Acc, `+0.040` AUC) |
| **`RWF-400` Fight Recall / Specificity** | `84.0%` / `77.5%` | **`85.5%–88.0%` / `87.5%–90.0%`** |
| **`RLVS-399` Zero-Shot — NonFight False Alarms ↓** | `66.5%` | **`8.5%` (`-58.0 pp`)** |
| **Unseen Sports / Running / Fire (`N = 213`) Alert FP ↓** | `69.48%` (`148/213`) | **`0.0%` (`0/213`)** |
| **Unseen Peaceful Crowds (`6` Seqs, `N = 92`) Violent FP ↓** | Not Evaluated | **`0.0%` (`0/92`)** |
| **32-Video Real Stress Test (6 Datasets, 12 Scenarios)** | `16/32` (`50.0%`) exact | **`32/32` (`100.0%`) exact** |
| **CPU-Only Latency (PyTorch FP32, NO GPU / 2s window)** | `>600 ms` (Flow slow) | **`~347 ms` (`5.8×` real-time; faster in OpenVINO!)** |

---

## 2. Exact Checkpoint Checksums & Model Constants

| Asset | File | SHA-256 |
|---|---|---|
| **Violence Model (`S3D`)** | `models/s3d_kinetics_violence_best.pth` | `11c8c02f0ea9873a1b6703a95fd08d6c913415f9844c2d0e3f4a114fccaa4b4a` |
| **Person Detector (`YOLO11n`)** | `models/yolo11n.pt` | `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` |

### Frozen Calibration & Pipeline Constants (Fitted Strictly on `val_calib`)
```python
# Preprocessing (NO Optical Flow, NO 112x112 ROI Crop!)
NUM_FRAMES = 16
TARGET_FPS = 7.5
FRAME_SIZE = 224
K400_MEAN = (0.43216, 0.394666, 0.37645)
K400_STD  = (0.22803, 0.22145, 0.216989)

# Calibrated Violence Thresholds
VIOLENCE_TEMPERATURE = 1.341072
VIOLENCE_TAU_RAW = 0.4331
VIOLENCE_THRESHOLD = 0.4500          # tau_cal = sigmoid(logit(0.4331) / 1.341072)
VIOLENCE_BORDERLINE_MARGIN = 0.08    # Symmetric band: Normal < 0.37 | Borderline [0.37, 0.53) | Alert >= 0.53
VIOLENCE_ALERT_THRESHOLD = 0.5300    # TAU_CAL + 0.08
VIOLENCE_NORMAL_FLOOR = 0.3700       # TAU_CAL - 0.08
VIOLENCE_FAST_ALERT = 0.8000         # Instant Window-1 alert (0s delay); 0.53..0.80 requires 2 consecutive windows
# Smart <2 Person Fallback (REPLACES hard VIOLENCE_MIN_PERSONS = 2, which dropped blurry CCTV fights!)
VIOLENCE_0PERSON_OVERRIDE = 0.8000   # 0 persons detected (pure fire/empty): only alert if S3D >= 0.80
VIOLENCE_1PERSON_OVERRIDE = 0.5900   # 1 person detected (overlapping fighters merged into 1 box): require >= 0.59

# Stage 1 Depth-Aware Multi-Group DBSCAN (3+ tightly packed people)
YOLO_MODEL = "yolo11n.pt"
YOLO_CONF = 0.25
YOLO_IOU = 0.50
YOLO_IMGSZ = 640
GROUP_MIN_SIZE = 3
GROUP_EPS_FOOT_H = 1.00
GROUP_MIN_HEIGHT_RATIO = 0.55
GROUP_VERT_DEPTH_WEIGHT = 1.30
GROUP_MIN_PACK_DENSITY = 0.42
GROUP_MIN_AVG_DEGREE = 1.60
BYSTANDER_MOTION_RATIO = 0.35
```

---

## 3. Exact File-by-File Changes in `Backend1_Safety`

### Step 1 — Export `s3d_kinetics_violence_best.pth` to OpenVINO IR (Single Input!)
Run this once on your OpenVINO machine (replaces the old 2-input `(rgb, flow)` OpenVINO model with a much simpler **single-input** `(1, 3, 16, 224, 224)` model):

```python
import torch
import torch.nn as nn
import torchvision.models.video as vm
import openvino as ov

def build_s3d_binary(dropout: float = 0.3) -> nn.Module:
    m = vm.s3d(weights=None)
    m.classifier = nn.Sequential(nn.Dropout(p=dropout), nn.Conv3d(1024, 1, kernel_size=1, stride=1, bias=True))
    return m

ck = torch.load("models/s3d_kinetics_violence_best.pth", map_location="cpu", weights_only=True)
model = build_s3d_binary(0.3).eval()
model.load_state_dict(ck["model_state_dict"], strict=True)

dummy_rgb = torch.randn(1, 3, 16, 224, 224, dtype=torch.float32)
ov_model = ov.convert_model(model, example_input=dummy_rgb, input=[("rgb", [1, 3, 16, 224, 224])])
ov.save_model(ov_model, "models/s3d_violence_openvino/s3d_violence.xml", compress_to_fp16=False)
print("Exported single-input OpenVINO S3D cleanly!")
```

*(Recommended: start with `compress_to_fp16=False` for exact `< 1e-4` CPU FP32 parity against PyTorch, or test `compress_to_fp16=True` if parity stays `< 1e-3`.)*

---

### Step 2 — Update `safety_service/violence_notebook.py` (Delete Optical Flow & ROI Crop!)
1. **DELETE** `CorrectedFGN_v2`, Farnebäck optical flow (`cv2.calcOpticalFlowFarneback`), motion-PDF `112×112` ROI cropping, and per-clip z-score standardization.
2. **REPLACE** with the exact full-frame `S3D` preprocessing + depth-aware 3+ multi-group clustering + bystander pruning below:

```python
import math
from collections import deque
import cv2
import numpy as np
import torch
import torch.nn as nn
import torchvision.models.video as vm

K400_MEAN = np.array([0.43216, 0.394666, 0.37645], dtype=np.float32).reshape(1, 3, 1, 1, 1)
K400_STD  = np.array([0.22803, 0.22145, 0.216989], dtype=np.float32).reshape(1, 3, 1, 1, 1)

def build_s3d_binary(dropout: float = 0.3) -> nn.Module:
    m = vm.s3d(weights=None)
    m.classifier = nn.Sequential(nn.Dropout(p=dropout), nn.Conv3d(1024, 1, kernel_size=1, stride=1, bias=True))
    return m

def preprocess_16_rgb_for_s3d(frames_rgb_16: list[np.ndarray]) -> np.ndarray:
    """Input: 16 RGB uint8 frames (any HxW). Output: float32 (1, 3, 16, 224, 224)."""
    assert len(frames_rgb_16) == 16
    resized = np.stack([cv2.resize(f, (224, 224), interpolation=cv2.INTER_AREA) for f in frames_rgb_16], axis=0)
    x = resized.transpose(3, 0, 1, 2)[None].astype(np.float32) / 255.0  # (1, 3, 16, 224, 224)
    return (x - K400_MEAN) / K400_STD

def calibrate_logit(logit: float, temperature: float = 1.341072) -> tuple[float, float]:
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
    """Finds multiple tight same-depth groups G1, G2, G3... (>=3 people) without chaining across tables/depths."""
    n = len(boxes)
    if n == 0:
        return {"n_persons": 0, "groups": [], "person_group_id": [], "has_close_pair": False, "boxes": boxes}
    if n == 1:
        return {"n_persons": 1, "groups": [], "person_group_id": [-1], "has_close_pair": False, "boxes": boxes}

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
                    adj[i].append(j); adj[j].append(i)

    raw_labels = [-1] * n
    cid = 0
    for i in range(n):
        if raw_labels[i] != -1 or len(adj[i]) + 1 < 3:
            continue
        q = deque([i]); raw_labels[i] = cid
        while q:
            u = q.popleft()
            if len(adj[u]) + 1 >= 3:
                for v in adj[u]:
                    if raw_labels[v] == -1:
                        raw_labels[v] = cid; q.append(v)
        cid += 1

    valid_groups = []
    for c in range(cid):
        idxs = [i for i, l in enumerate(raw_labels) if l == c]
        if len(idxs) < min_group_size:
            continue
        pts, area_sum = [], 0.0
        for i in idxs:
            b = boxes[i]
            area_sum += max(1.0, float((b[2] - b[0]) * (b[3] - b[1])))
            pts.extend([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]])
        hull = cv2.convexHull(np.array(pts, dtype=np.float32))
        pack_density = area_sum / max(1.0, float(cv2.contourArea(hull)))
        avg_deg = float(np.mean([sum(1 for v in adj[i] if v in idxs) for i in idxs]))
        if pack_density >= min_pack_density and avg_deg >= min_avg_degree:
            gb = boxes[idxs]
            valid_groups.append({
                "member_idxs": idxs,
                "size": len(idxs),
                "pack_density": round(pack_density, 2),
                "avg_degree": round(avg_deg, 2),
                "union_xyxy": [float(gb[:, 0].min()), float(gb[:, 1].min()), float(gb[:, 2].max()), float(gb[:, 3].max())],
                "hull": hull.astype(np.int32),
            })

    valid_groups.sort(key=lambda g: (0.5 * (g["union_xyxy"][0] + g["union_xyxy"][2]), -g["size"]))
    person_gid = [-1] * n
    for gi, g in enumerate(valid_groups):
        g["gid"] = gi + 1
        for i in g["member_idxs"]:
            person_gid[i] = gi + 1
    return {"n_persons": int(n), "groups": valid_groups, "person_group_id": person_gid, "has_close_pair": has_close_pair, "boxes": boxes}
```

---

### Step 3 — Update `safety_service/config.py`, `safety_service/violence.py`, `safety_service/jobs.py`, and `backend/app/safety/detections.py`

1. **`safety_service/config.py`:**
   - Update `VIOLENCE_THRESHOLD = 0.45`, `VIOLENCE_TEMPERATURE = 1.341072`, `VIOLENCE_BORDERLINE_MARGIN = 0.08`, `VIOLENCE_FAST_ALERT = 0.80`, `VIOLENCE_MIN_PERSONS = 2`.
   - Point YOLO detector to `yolo11n.pt` (shared with Person-ID, `conf=0.25, iou=0.50`).
2. **`safety_service/violence.py` (`final_state` + OpenVINO inference):**
   - Feed single tensor `{"rgb": preprocess_16_rgb_for_s3d(frames_16)}` into OpenVINO `s3d_violence.xml` → single logit → `p_cal = sigmoid(logit / 1.341072)`.
   - **Symmetric borderline band:**
     - `p_cal >= threshold + margin` (`>= 0.53`) → `VIOLENCE` (`LVG` if `len(groups) > 0`, else `F`)
     - `p_cal >= threshold - margin` (`[0.37, 0.53)`) → `BORDERLINE` (`UNKNOWN`)
     - `p_cal < threshold - margin` (`< 0.37`) → `NO_VIOLENCE` (`LPG` if `len(groups) > 0`, else `N`)
   - *(Optional per-group scoring: when `len(groups) > 0`, batch each group's context-padded crop `>= 38%` frame size alongside the full frame into `S3D` and weight `0.85 * p_crop + 0.15 * p_global` so each group `G1, G2, G3` gets its own `PEACEFUL` vs. `VIOLENT` label!)*
3. **`safety_service/jobs.py` (`on_window`):**
   - **Fast High-Confidence Path + 2-Window Persistence:**
     - If `p_cal >= 0.80`: send violence alert **immediately on Window 1** (`0s` delay!).
     - If `0.53 <= p_cal < 0.80`: increment `streak`; send alert only when `streak >= 2` consecutive shifted windows (reset `streak = 0` otherwise).
4. **`backend/app/safety/detections.py`:**
   - Replace the hard `VIOLENCE_MIN_PERSONS = 2` cutoff with the **smart fallback**: `0` persons only alerts if `confidence >= 0.80`, `1` person requires `confidence >= 0.59`, and `>= 2` persons uses the normal symmetric threshold (`>= 0.53`). (With `S3D`, pure fire already scores `~0.07–0.14`, so hard-blocking `< 2` people is no longer needed and would only drop real blurry/occluded CCTV fights.)
   - Fix `is_borderline` to symmetric `confidence < settings.violence_threshold + settings.violence_borderline_margin` (`< 0.53`).
   - Add the `VIOLENCE_SUPPRESSED_FIRE_ACTIVE` guard from the original handoff plan (suppress violence if an open `FIRE` incident already exists on the same camera/upload, unless `has_close_pair` and `p_cal >= 0.80`).

---

## 4. Golden Verification Checkpoints (Must Pass After Swapping!)

### Golden Center-Window Scores on the 4 Standard Demo Clips (`seed=42`, NO Optical Flow)
Verify your OpenVINO `s3d_violence.xml` matches PyTorch CPU FP32 within **`< 0.001`** on these 4 exact clips:

| Demo Clip | PyTorch GPU FP16 `p_cal` | PyTorch CPU FP32 `p_cal` | Expected State |
|---|---:|---:|---|
| `01_fight_clear_TP__file_001601.avi` | `0.9092` | `0.9092` | **`VIOLENCE` (`F`/`LVG`)** |
| `02_nonfight_clear_TN__file_001808.avi` | `0.0616` | `0.0618` | **`NO_VIOLENCE` (`N`)** |
| `03_borderline_uncertain__file_001772.avi` | `0.1152` | `0.1150` | **`NO_VIOLENCE` (`N`)** |
| `04_hard_fight_FN_failure__file_001609.avi` | `0.0619` | `0.0619` | **`NO_VIOLENCE` (`N`)** *(known hard FN clip)* |

### Mandatory Backend Verification Commands
```bash
# 1. Verify OpenVINO vs PyTorch parity (< 0.001) & unit tests
pytest safety_service/tests/test_violence.py -v
pytest backend/tests/ -v

# 2. Re-run the 50 fire videos that previously failed 30/50 -> expect ~0/50!
python safety_service/scripts/violence_scores.py <50_fire_videos_folder> --windows --csv fire50_s3d_scores.csv
```
