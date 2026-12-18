# Ready-to-Send Messages for Your Teammate (`Backend1_Safety`)

Copy and paste whichever message fits best!

---

## MESSAGE 1 — Quick Message to Send Your Teammate (WhatsApp / Slack / Discord)

> Hey! We completely upgraded the Violence + Crowd Detection model to fix the fire, sports/running, and peaceful-crowd false alarms you saw on `Backend1_Safety`.
>
> **What changed (and why it's actually simpler for the backend now):**
> - Replaced the old `Exp C` (`CorrectedFGN_v2` + slow Farnebäck optical flow + `112×112` zoom) with a **Kinetics-400 pretrained RGB-only `S3D` model** (`s3d_kinetics_violence_best.pth`, `31.9 MB`) fine-tuned on `RWF-2000` + sports/running/fire hard negatives + real `MOT17` peaceful crowds.
> - **ZERO optical flow and ZERO `112×112` ROI crop needed anymore** — just 16 full-frame `224×224` RGB frames normalized with Kinetics-400 mean/std (`(1, 3, 16, 224, 224)` single input!).
> - Upgraded Stage 1 to **`yolo11n.pt`** (same model as Person-ID!) + **depth-aware 3+ person multi-group clustering** (`G1, G2, G3...`) + bystander pruning.
> - **Verified results on unseen tests:**
>   - `RWF-400` Official Test jumped **`80.75% → 87.75%`** (`0.8889 → 0.9289` ROC-AUC)
>   - Unseen Sports / Running / Fire (`213` clips) false alarms dropped **`69.5% → 0.0%`**
>   - Unseen `RLVS-399` NonFight false alarms dropped **`66.5% → 8.5%`**
>   - Unseen Peaceful Crowds (`MOT20`, `MOT17`, `PETS09`, `92` clips) violent false alarms = **`0.0%`**
>   - Tested on **32 unseen real videos** across 6 datasets: **`32/32` (100%)**, and **faster on CPU** (`~347 ms` per 2s window in PyTorch CPU, even faster in OpenVINO!).
>
> I attached `TEAMMATE_BACKEND1_SAFETY_HANDOFF.zip` which has:
> 1. `models/s3d_kinetics_violence_best.pth` + `models/yolo11n.pt` + checksums JSON
> 2. `BACKEND1_SAFETY_UPGRADE_PLAN.md` (exact file-by-file changes + OpenVINO export script + golden parity scores)
> 3. The 2 final executed notebooks + comparison charts.
>
> If you're using an AI coding agent on `Backend1_Safety`, just unzip this folder and paste the prompt in `MESSAGES_TO_SEND_TEAMMATE.md` (Message 2) — it has every exact file path, constant, and test command!

---

## MESSAGE 2 — Copy-Paste Prompt for Your Teammate's AI Coding Agent (Cursor / Claude / Antigravity / Copilot)

> **Instructions:** Unzip `TEAMMATE_BACKEND1_SAFETY_HANDOFF.zip` inside the workspace (or give the AI the unzipped folder path) and paste this exact prompt on branch `Backend1_Safety`:

```text
We are upgrading the violence & crowd detection model on branch `Backend1_Safety` from the old two-stream `Exp C` (CorrectedFGN_v2 + Farnebäck optical flow + 112x112 ROI crop) to our new verified single-input RGB-only `S3D` model + shared `YOLO11n` depth-aware 3+ multi-group clustering.

First, read `BACKEND1_SAFETY_UPGRADE_PLAN.md` and `models/MODEL_SHA256_AND_SPEC.json` from the attached `TEAMMATE_BACKEND1_SAFETY_HANDOFF` folder.

Then apply the exact upgrade step-by-step:
1. Verify SHA-256 of `models/s3d_kinetics_violence_best.pth` (`11c8c02f0ea9873a1b6703a95fd08d6c913415f9844c2d0e3f4a114fccaa4b4a`) and `models/yolo11n.pt` (`0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`), and place them into the backend's models directory (keep old `expC` archived/untouched as fallback if needed).
2. Export `s3d_kinetics_violence_best.pth` (`torchvision.models.video.s3d` with 1-logit head) to single-input OpenVINO IR (`input shape [1, 3, 16, 224, 224]`, name `rgb`) using the script in Section 3 Step 1 of `BACKEND1_SAFETY_UPGRADE_PLAN.md`.
3. Update `safety_service/violence_notebook.py`:
   - Remove Farnebäck optical flow, 112x112 motion-PDF ROI crop, and per-clip z-score normalization.
   - Implement exact full-frame 16x224x224 RGB preprocessing (`INTER_AREA`, `/255.0`, Kinetics-400 mean `[0.43216, 0.394666, 0.37645]`, std `[0.22803, 0.22145, 0.216989]`).
   - Add `detect_depth_aware_groups` (3+ tightly packed people, same depth `height_ratio >= 0.55`, ground-plane foot distance `eps=1.00`, `vert_weight=1.30`, packing density `>= 0.42`, avg degree `>= 1.60`) using `yolo11n.pt` (`conf=0.25, iou=0.50`).
4. Update `safety_service/config.py`, `safety_service/violence.py`, `safety_service/jobs.py`, and `backend/app/safety/detections.py`:
   - Calibration constants: `TEMPERATURE = 1.341072`, `VIOLENCE_THRESHOLD = 0.4500`, `VIOLENCE_BORDERLINE_MARGIN = 0.08` (symmetric band: Normal `< 0.37`, Borderline `[0.37, 0.53)`, Alert `>= 0.53`), `VIOLENCE_FAST_ALERT = 0.8000`, `VIOLENCE_MIN_PERSONS = 2`.
   - Fast high-confidence alert (`>= 0.80` alerts on Window 1) + 2-consecutive-window streak for moderate scores (`0.53..0.80`).
   - Add `VIOLENCE_SUPPRESSED_FIRE_ACTIVE` guard in `backend/app/safety/detections.py` when an open `FIRE` incident already exists on the same camera/upload.
5. Update and run `pytest safety_service/tests/test_violence.py -v` and `pytest backend/tests/ -v`:
   - Confirm `test_real_openvino_scores_equal_pytorch` runs with the real `s3d_violence.xml` and matches PyTorch CPU FP32 within `< 0.001` (golden 4 demo clip scores in `MODEL_SHA256_AND_SPEC.json`: `0.9092`, `0.0618`, `0.1150`, `0.0619`).
6. Re-run `safety_service/scripts/violence_scores.py` on our 50 fire test videos and report the new false-positive count (was 30/50 on old `Exp C`, should drop near 0/50!).
```
