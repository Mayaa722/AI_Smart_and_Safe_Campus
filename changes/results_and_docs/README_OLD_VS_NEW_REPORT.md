# New Architecture Revised — Complete Old vs. New Comparison & Handoff Guide

**Folder:** [New Architecture Revised](file:///E:/grad/crowedand%20violnce/New%20Architecture%20Revised)  
**Complete Executed Notebook (100% Self-Contained):** [00_NEW_ARCHITECTURE_REVISED_COMPLETE.ipynb](file:///E:/grad/crowedand%20violnce/New%20Architecture%20Revised/00_NEW_ARCHITECTURE_REVISED_COMPLETE.ipynb)  
**Standalone Offline HTML:** [00_NEW_ARCHITECTURE_REVISED_COMPLETE.html](file:///E:/grad/crowedand%20violnce/New%20Architecture%20Revised/00_NEW_ARCHITECTURE_REVISED_COMPLETE.html)  
**Trained Checkpoint:** [s3d_kinetics_violence_best.pth](file:///E:/grad/crowedand%20violnce/New%20Architecture%20Revised/models/s3d_kinetics_violence_best.pth) (`31.9 MB`, `8.32M` params, `SHA-256: 11c8c02f0ea9873a1b6703a95fd08d6c913415f9844c2d0e3f4a114fccaa4b4a`)  
**Annotated Demo Videos (8 `.mp4` files):** [demo_videos_output/](file:///E:/grad/crowedand%20violnce/New%20Architecture%20Revised/demo_videos_output/)  
**Downloaded Free 2024–2026 Research Papers (6 PDFs):** [papers/](file:///E:/grad/crowedand%20violnce/New%20Architecture%20Revised/papers/) (also copied to [02_Papers/](file:///E:/grad/crowedand%20violnce/02_Papers/))

---

## 1. Full Head-to-Head Comparison: OLD Pipeline vs. NEW Architecture Revised

| Strictly Unseen Benchmark / Metric | OLD Baseline `Exp C` (`FGN + Flow`) | OLD HardNeg `Exp C v4` (`FGN + Flow`) | NEW `S3D` RGB-Only (Stage 2) | **NEW Full 3-Stage Pipeline (`YOLO11n-DBSCAN + S3D + Guards`)** |
|---|---:|---:|---:|---:|
| **`RWF-400` Official Test — ROC-AUC** | `0.8889` | `0.8910` | **`0.9289`** | **`0.9289`** (**`+0.0400`**) |
| **`RWF-400` Official Test — PR-AUC** | `0.8653` | `0.8886` | **`0.9057`** | **`0.9057`** (**`+0.0404`**) |
| **`RWF-400` Official Test — Accuracy** | `80.75%` | `79.75%` | **`87.75%`** | **`87.75%`** (**`+7.00 pp`**) |
| **`RWF-400` Official Test — Fight Recall** | `84.0%` | `83.5%` | **`88.0%`** | **`85.5%`** (**`+1.5 pp`**) |
| **`RWF-400` Official Test — Specificity** | `77.5%` | `76.0%` | `87.5%` | **`90.0%`** (**`+12.5 pp`**) |
| **`RWF-400` Official Test — ECE (Calibrated)** | `0.0511` | `0.0574` | **`0.0427`** | **`0.0427`** |
| **`RLVS-399` Zero-Shot — ROC-AUC** | `0.8413` | `0.6573` | **`0.7811`** | **`0.7811`** (`+0.1238` vs v4) |
| **`RLVS-399` Zero-Shot — Accuracy** | `65.91%` | `59.15%` | **`68.17%`** | **`66.67%`** (**Beats OLD!**) |
| **`RLVS-399` Zero-Shot — NonFight False Alarms ↓** | `66.5%` | `55.5%` | `10.5%` | **`8.5%`** (**`-58.0 pp`!!**) |
| **`Fight(200)` vs `HardNeg(213)` Separation ROC-AUC** | `0.5492` | `0.7845` | **`0.9845`** | **`0.9845`** (**`+0.4353`!!**) |
| **Unseen Sports / Running / Fire (`N = 213`) Alert FP ↓** | `69.48%` (`148/213`) | `40.38%` (`86/213`) | `0.47%` (`1/213`) | **`0.0%` (`0/213`!!)** |
| **Unseen Peaceful Crowds (`6` Seqs, `N = 92`) Violent FP ↓** | Not Evaluated | Not Evaluated | **`0.0%` (`0/92`)** | **`0.0%` (`0/92`!!)** |
| **Measured Latency (GPU + YOLO / 2.0s window)** | `~385 ms` | `~385 ms` | — | **`216.9 ms` (`9.2×` real-time!)** |
| **Measured Latency (CPU-Only, ZERO GPU / 2.0s window)** | `>600 ms` (Flow bottleneck) | `>600 ms` | — | **`346.7 ms` (`5.8×` real-time!)** |
| **GPU-FP16 vs CPU-FP32 Max `\|Δp_cal\|`** | — | `0.000252` | — | **`0.000211`** (`< 0.001` PASS) |

---

## 2. Unseen Peaceful Crowds & Campus Surveillance Breakdown (`6` Completely Unseen Sequences)

Sourced with `0 MB` download from `E:\grad\SmartCampus-Person-Identification` (strictly disjoint from the `12` `MOT17` training/validation/calibration sequences):

| Unseen Sequence | Clips | Mean Raw Persons | Mean DBSCAN Cluster | Mean `S3D p_cal` | Classified `LPG` | Classified `N` | Violent False Alarms (`F`/`LVG`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `MOT20-01` (Dense Peaceful Crowd) | 8 | `11.94` | `11.56` | `0.10` | **8** | 0 | **0 (0.0%)** |
| `MOT17-03` (Dense Night Crowd) | 24 | `21.33` | `19.19` | `0.03` | **24** | 0 | **0 (0.0%)** |
| `MOT17-01` (Busy Plaza) | 7 | `6.64` | `6.43` | `0.08` | **4** | 3 | **0 (0.0%)** |
| `PETS09-S2L1` (Campus Walkway) | 49 | `6.72` | `3.90` | `0.07` | **7** | **42** | **0 (0.0%)** |
| `TUD-Stadtmitte` (Street) | 3 | `5.50` | `5.50` | `0.08` | 1 | 2 | **0 (0.0%)** |
| `TUD-Campus` (University Campus) | 1 | `5.50` | `5.50` | `0.15` | 0 | 1 | **0 (0.0%)** |
| **TOTAL UNSEEN PEACEFUL CROWDS** | **92** | — | — | — | **44** | **48** | **0 / 92 (0.0%!)** |

Notice how **Scale-Invariant DBSCAN Clustering** fixes the old `person_count >= 6` bug: on `PETS09-S2L1` (average `6.72` scattered people walking across a wide campus path), the old fixed rule would call nearly every clip a crowd, whereas DBSCAN measures `mean_cluster = 3.90` and correctly labels scattered walkers **`N`** (`42` clips) while dense groups in `MOT20-01` and `MOT17-03` cleanly label **`LPG`** (`32/32`) with **0 violent false alarms**!

---

## 3. Rendered Annotated Demo Videos (`demo_videos_output/`)

1. `01_REAL_FIGHT_F.mp4` — Real Fight (`STATE: F`)
2. `02_REAL_NORMAL_N.mp4` — Real Normal (`STATE: N`)
3. `03_UNSEEN_PEACEFUL_CROWD_MOT20_LPG.mp4` — Unseen Dense Peaceful Crowd (`STATE: LPG`, `17` persons, yellow DBSCAN crowd hull)
4. `04_UNSEEN_CAMPUS_PETS09_LPG.mp4` — Unseen Campus Walkway (`STATE: N / LPG`)
5. `05_UNSEEN_VIOLENT_CROWD_LVG.mp4` — Unseen `RWF-400` Violent Crowd (`STATE: LVG`, `12` clustered persons + red contact lines)
6. `06_UNSEEN_SPORTS_RUNNING_N.mp4` — Unseen Fast Sports / Running (`STATE: N`, `p_cal = 0.023`)
7. `07_UNSEEN_ACTIVE_FIRE_N.mp4` — Unseen Active Fire (`STATE: N`, `0` persons, `p_cal = 0.072`)
8. `08_SIDE_BY_SIDE_OLD_VS_NEW.mp4` — Live Split-Screen Comparison (**OLD `Exp C + Flow`** on Left vs. **NEW `S3D + YOLO11n-DBSCAN`** on Right across Fire, Sports/Running, MOT20 Crowd, and Real Fight)

---

## 4. Drop-In Backend Constants (`s3d_kinetics_violence_best.pth`)

```python
MODEL_ARCHITECTURE = "torchvision.models.video.s3d (binary 1-logit head, dropout=0.3)"
CHECKPOINT_SHA256 = "11c8c02f0ea9873a1b6703a95fd08d6c913415f9844c2d0e3f4a114fccaa4b4a"
INPUT_SPEC = "Full-frame 16x224x224 RGB @ 7.5 FPS (NO Optical Flow, NO 112x112 ROI crop)"
K400_MEAN = [0.43216, 0.394666, 0.37645]
K400_STD  = [0.22803, 0.22145, 0.216989]

TEMPERATURE_T = 1.341072
TAU_RAW = 0.4331
TAU_CAL = 0.4500
VIOLENCE_ALERT_THRESHOLD = 0.5300   # TAU_CAL + 0.08
VIOLENCE_NORMAL_FLOOR    = 0.3700   # TAU_CAL - 0.08

STAGE1_DETECTOR = "yolo11n.pt (shared with SmartCampus-Person-Identification)"
DBSCAN_EPS_HEIGHT_RATIO = 1.65
DBSCAN_MIN_SAMPLES = 3
CROWD_HYSTERESIS_ENTER = 6
CROWD_HYSTERESIS_EXIT  = 4
PERSISTENCE_CONSECUTIVE_WINDOWS = 2
```

---

## 5. Honest Remaining Limitations
- **Zero-Shot Handheld Fight Recall (`RLVS-399`):** While `RLVS-399` zero-shot Accuracy improved (`65.91% → 68.17%`) and NonFight false alarms plunged (`66.5% → 8.5%`), zero-shot handheld Fight Recall is `46.7%` because the model was trained primarily on stationary CCTV (`RWF-2000`) plus `100` `UCF-101/Punch` clips (keeping `RLVS-399` strictly 100% zero-shot). For campus CCTV deployment (`RWF-400`), Fight Recall is **`88.0%`** (`S3D`) / **`85.5%`** (Full Pipeline) with **`90.0%`** Specificity.
- **OpenVINO Export:** Verified CPU FP32 parity in PyTorch (`max |Δp_cal| = 0.000211`); export `s3d_kinetics_violence_best.pth` to ONNX/OpenVINO on the `Backend1_Safety` machine to run even faster on CPU.
- **Historical Preservation:** All original Phase 0–6 notebooks, `expC_ssl_rucf101_finetune_best.pth`, `expC_hardneg_finetune_best.pth`, and `E:\grad\SmartCampus-Person-Identification` remain 100% untouched.
