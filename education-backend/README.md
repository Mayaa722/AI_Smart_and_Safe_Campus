# AI Smart & Safe Campus: Backend

One FastAPI backend for two websites:

- **Website 1 (campus):** Student, Professor, Therapist
- **Website 2 (safety):** Security, Clinic

So far: project setup, login and roles (step 1), the Safety module: incidents, campus alerts, clinic requests (step 2A), uploaded videos with the fire/smoke model (step 2B), the live browser camera (step 2C) and EXPERIMENTAL violence detection on uploaded videos (step 2D). The Education module: lectures, AI summaries and explanations, tutor and practice quizzes.

## Education release on Windows

Use 64-bit Python 3.13, Git, PowerShell 7 and Docker Desktop with Linux containers. For GPU mode use an NVIDIA driver compatible with CUDA 12.6. The reference laptop has 6 GiB VRAM and 16 GB RAM. Leave room for the packages, two full models (~4.5 GB) and indexes. After the branch is published, use the first two lines to clone into a short path. With the source ZIP, open the extracted repository root and start at python --version.

~~~powershell
git clone --branch Education_Final_Optimized https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git campus
Set-Location campus
python --version
.\Setup-Education.ps1
.\Test-Education.ps1
.\Start-Education.ps1 -SeedDemo
~~~

Setup creates .venv-education, installs torch and both requirements files, runs pip check and downloads pinned BAAI snapshots into $HOME\.smart_campus\models\education. For an existing copy pass -Assets with the parent of embedding and reranker. Use -Wheelhouse with local wheel directories for offline pip. Setup generates random database, service and demo secrets on first run. Keep .env private. Existing files are preserved, so merge missing settings from .env.example on upgrades. Keep DB passwords URL-safe. **Generation starts disabled.** Follow [TEAM_HANDOFF.md](TEAM_HANDOFF.md) to choose providers and explicitly enable it.

- **CPU fallback**. Use .\Setup-Education.ps1 -Cpu instead on a new installation. If .env exists, set both SEARCH_EMBED and SEARCH_RANK to cpu. A CUDA build can also run in CPU mode. Expect higher RAM use and slower searches.
- **GPU**. Set both values to cuda16, SEARCH_DEPTH=30, SEARCH_THREADS=0, SEARCH_DOCUMENTS=3 and SEARCH_LOW_MEMORY=false. Leave the result cache off. Use one search worker and one API worker. Avoid reload and multiple instances.
- **Database**. Start runs docker compose up -d --wait db, then runs python -m alembic upgrade head in backend. The first empty volume creates campus and campus_test. For your own PostgreSQL 16 create both databases with the configured owner and pass -ExternalPostgres. Verify DB_PORT if port 5432 is busy. SeedDemo adds missing demo accounts and course DEMO101. It leaves existing passwords intact.
- **Services**. Start launches loopback search on 8200, waits for health and runs the backend on 8000. Stop with Ctrl+C. For separate terminals use .\Start-Education.ps1 -SearchOnly and .\Start-Education.ps1 -BackendOnly -SeedDemo. Check education-search.log for startup errors. If port 8200 is in use, stop your previous worker or use -BackendOnly with your existing configured service. Stop the database with docker compose stop db.
- **Checks**. From another terminal run the commands below. The optional PostgreSQL tests migrate and clear the separate test database. Only use a disposable POSTGRES_TEST_DB. Provider HTTP is mocked in tests.

~~~powershell
Invoke-RestMethod http://127.0.0.1:8200/health
Invoke-RestMethod http://127.0.0.1:8000/health
.\Test-Education.ps1 -Postgres
~~~

Open [API docs](http://127.0.0.1:8000/docs). See [Education workflows](#education-workflows), [request integration](ABDULLAH_REQUEST_INTEGRATION.md) and [test results](FINAL_TEST_RESULTS.md). Safety services are optional for Education.


Demo users (passwords are the `DEMO_PASSWORD_*` values in your `.env`):

| Role | Email | Website |
|---|---|---|
| Student | student@campus.test | campus |
| Professor | professor@campus.test | campus |
| Therapist | therapist@campus.test | campus |
| Security | security@campus.test | safety |
| Clinic | clinic@campus.test | safety |

## Education workflows

Use a synthetic lecture for a demo. Real generation can cost money. A live provider receives relevant lecture material and requests. Confirm permission before using student data.

1. POST /auth/campus/login with the professor email and password. Use the returned bearer token. Under /education/professor, GET /courses and POST /courses/{course_id}/lectures with a title. Upload a PDF, PPTX or DOCX up to 50 MB via POST /lectures/{lecture_id}/materials.
2. Read job_id from the response (job.job_id for uploads). If an upload returns a null job because the professor is busy, start /materials/{material_id}/process when free. For each queued job poll GET /education/jobs/{job_id} as the same user. QUEUED and RUNNING precede DONE with result IDs or FAILED with an error. Wait for the material to be READY.
3. POST /lectures/{lecture_id}/content with {"content_type":"SUMMARY"} or {"content_type":"EXPLANATION","topic":"TCP"}. Check the claims and citations via GET /content/{content_id}. POST /content/{content_id}/approve then /publish on that content. Use /reject to withdraw it. Serve the published version for repeat reads.
4. Log in as the enrolled student. Under /education/student, GET /courses/{course_id}/lectures and /lectures/{lecture_id}. POST /lectures/{lecture_id}/tutor with {"mode":"DIRECT"} then POST /tutor/{session_id}/messages with {"text":"What is TCP?"}. For practice POST /lectures/{lecture_id}/quizzes with {"questions":3}. Retrieve /quizzes/{quiz_id}, POST /quizzes/{quiz_id}/attempts and submit once at POST /attempts/{attempt_id}/submit. See the API schemas for answer format.
5. For earlier uploads, back up the database and files first. Inspect originals for sensitive material, then POST /education/professor/materials/{material_id}/process. For changes upload a new version. Regenerate and review official content before publishing. Check student visibility against the published version. Keep private storage outside the web root. Scan complex documents manually for embedded objects or sensitive metadata.


## Safety AI service (uploaded videos)

The fire and smoke model runs in a separate service (`safety_service` folder), so heavy video work never slows the websites. The service never writes to the database: it downloads the uploaded video from the backend, then sends progress and detections back to the backend.

**One-time setup.** The model files are not in git. Copy them from the `fire-smoke/inference-demo` branch into a folder outside the project. The commands below use `.smart_campus\models` in your user folder, which is the default `MODEL_DIR`:

```powershell
$m = "$env:USERPROFILE\.smart_campus\models"
New-Item -ItemType Directory -Force "$m\studentA_best_openvino_model" | Out-Null
$src = "origin/fire-smoke/inference-demo:safety_ai/fire_smoke/Yolo_Fire_inference/models"
git show "${src}/config.json" > "$m\config.json"
foreach ($f in "metadata.yaml", "studentA_best.xml") { git show "${src}/studentA_best_openvino_model/$f" > "$m\studentA_best_openvino_model\$f" }
cmd /c "git show ${src}/studentA_best_openvino_model/studentA_best.bin > `"$m\studentA_best_openvino_model\studentA_best.bin`""
```

(`cmd /c` copies the `.bin` file byte for byte. PowerShell's `>` would damage it.)

The service has its own Python environment, kept outside OneDrive because the AI packages are large:

```powershell
$v = "$env:USERPROFILE\.smart_campus\venvs\safety_service"
py -3.12 -m venv $v
& "$v\Scripts\python.exe" -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r safety_service\requirements.txt
```

**Run it** in a second PowerShell window while the backend is running:

```powershell
cd safety_service
& "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\Activate.ps1"
uvicorn main:app --host 127.0.0.1 --port 8100
```

It also needs the violence model files (see "Violence on uploaded videos" below). It stops with a clear message if `SAFETY_SERVICE_KEY` is empty or model files are missing. Check it at http://127.0.0.1:8100/health.

**How an upload works:**
1. Security uploads a video (`POST /safety/uploads`) and enters where it was filmed. The limits are settings: 500 MB, mp4/avi/mov/mkv, 10 minutes.
2. The service checks 5 frames per second, and sends at most one detection per class (fire, smoke) per second of video, with the best frame as evidence and its time in the video.
3. Detections become incidents exactly as for cameras, and the upload ends as DONE or FAILED with a reason. If the service was not running, Security can retry (`POST /safety/uploads/{id}/process`).
4. Videos are deleted 30 days (a setting) after their incident ended.

**Service tests** (fake model, no model files needed):

```powershell
cd safety_service
& "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\python.exe" -m pytest
```

**Check the smoke threshold on your own videos.** The script only reads the videos:

```powershell
cd safety_service
& "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\python.exe" scripts\smoke_confidences.py D:\path\to\videos
```

## Violence on uploaded videos (EXPERIMENTAL)

> **EXPERIMENTAL: do not rely on it.** Violence detection gives many false alarms, and we have not tested it on real fights yet. Security must check every violence incident. See "Known limit" below.

Every uploaded video is also checked for violence, in the same pass as fire and smoke. The model is Exp C from the `violence-and-crowd` branch, with the YOLOv8n people counter.

**One-time setup.** Copy the two model files into a folder outside the project (the default `VIOLENCE_MODEL_DIR`). Run this from the project folder:

```powershell
$v = "$env:USERPROFILE\.smart_campus\models\violence"
New-Item -ItemType Directory -Force $v | Out-Null
git fetch origin violence-and-crowd
cmd /c "git show origin/violence-and-crowd:Models/FGN_VICREG_RUCF101/expC_ssl_rucf101_finetune_best.pth > `"$v\expC_ssl_rucf101_finetune_best.pth`""
cmd /c "git show origin/violence-and-crowd:Models/YOLO_PERSON_DETECTION/yolov8n_spatial_gate_ultralytics2023_104fps.pt > `"$v\yolov8n_spatial_gate_ultralytics2023_104fps.pt`""
```

**What happens with a score** (calibrated, from 0 to 1):

| Score | Result |
|---|---|
| 0.493 or higher | Violence incident with HIGH severity, sent to Security |
| from 0.413 up to 0.493 | Incident with MEDIUM severity, marked "Borderline, needs review", sent to Security |
| lower | Nothing |

If a later part of the video scores 0.493 or higher, a borderline incident that is still waiting for review becomes a normal one with HIGH severity. A severity that Security changed by hand is kept.

**At least 2 people.** If fewer than `VIOLENCE_MIN_PERSONS` (default 2) people are seen in the scored window, no violence incident is created and an open one is not changed. The score, people count and time are only saved in the audit log (`VIOLENCE_TOO_FEW_PEOPLE`). The people counter can miss someone, so a real fight can be missed too. 0 turns this rule off.

The highest people count of the video is stored. From 6 people (`CROWD_THRESHOLD`) the video is shown as crowded. A crowd is never an incident.

### Compare the scores with the research notebook

`violence_scores.py` scores a folder of videos and prints the video name, raw score, calibrated score, people count and final state. It only reads the videos and needs no database, backend or `.env`.

1. Get the branch: `git clone -b Backend1_Safety https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git`, then `cd AI_Smart_and_Safe_Campus`.
2. Create the service's Python environment (see "Safety AI service" above).
3. Copy the two violence model files (the commands above).
4. Run the script:

```powershell
cd safety_service
$py = "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\python.exe"
& $py scripts\violence_scores.py D:\path\to\videos --csv scores.csv
```

- By default it scores one window from the middle of each video, exactly like the notebook, so these are the numbers to compare.
- `--windows` shows the highest of all windows, which is what the app uses.
- `--device cuda` uses the GPU in half precision like the notebook. It needs a CUDA build of torch.
- Small differences (about 0.01 or less) are expected between CPU and GPU. The notebook's saved evaluation also used a different ROI seed for each clip (guess 2), which can change a score more.
- "notebook state" is the notebook's own rule (N, F, LPG, LVG, UNKNOWN). "final state" is what the app does with that window.

### Known limit: false alarms on other scenes

Exp C was trained on fight videos. On our 50 fire test videos it gave "Violence" for 30 and "Borderline" for 1, scoring only the middle window. The 3 violence alarms we looked at closely (a burning bus, a bin lorry, a campfire) showed no fight. So expect many false alarms on scenes with strong movement or flames. The rule of at least 2 people would leave 10 of those 30, plus the borderline one. In the full app, which checks every window, 2 of the 3 videos above still gave a violence incident. Security reviews every incident before any alert is sent. No threshold was changed to hide this.

### Guesses to check

The model and preprocessing are copied exactly from `00_SMART_CAMPUS_COMPLETE_RESEARCH_EXECUTED.ipynb` into `safety_service/violence_notebook.py`. These choices are ours, not the notebook's:

1. **Sliding windows.** The notebook scores one window from the middle of a short clip, and its timeline option only looks at an early, a middle and a late one. We score a 16-frame window (about 2 seconds) every 2 seconds, plus a last one that ends on the last frame. More windows mean more chances of a false alarm on a long video.
2. **ROI seed.** The crop position uses random samples. The notebook's evaluation used seed 42 plus the clip number. We always use 42.
3. **CPU instead of GPU.** The notebook ran on a GPU in half precision. We run on the CPU in full precision, through OpenVINO for speed. A test checks that OpenVINO and PyTorch agree to 0.0001.
4. **Two notebooks, two architectures.** The "Clean" notebook defines a different `CorrectedFGN_v2`. We use the research notebook's version. The checkpoint loads with `strict=True` and has exactly 274,449 parameters.
5. **Borderline.** The notebook calls scores within 0.08 on either side of the threshold UNKNOWN. We mark only the lower side as borderline. From the threshold up it is violence.
6. **People count.** We store the highest count of 3 frames per window and compare it with 6. The notebook compares the median of the 3 frames with 6, so we show "crowded" a little more easily.
7. **Length unknown or wrong.** If a video ends inside a window, missing frames repeat the last one, as the notebook does, and the window counts only if at least half of its frames were read.
8. **At least 2 people.** This rule is ours. It uses the highest count of the window's 3 frames.

## Live browser camera

Security can use the browser's camera for live fire and smoke detection. The browser sends JPEG frames to `/ws/safety/camera`, the backend passes them to the Safety AI service, and the boxes come back live. Detections become incidents for that camera, with the same rules as every other detection.

- **Rate:** at most 5 frames per second (`LIVE_MAX_FPS`). Only the newest frame waits for the model, and older ones are dropped, so there is no growing delay.
- **One user at a time** per camera. A second user gets a clear message.
- **Sessions:** sending frames is not user activity. The camera stops within a minute after the session expires or the user signs out.

**Try it with the DEV TEST PAGE (not the real frontend):**

1. Set `DEV_TEST_PAGE=true` in `.env`, then start the backend and the Safety AI service.
2. Open http://127.0.0.1:8000/dev/live-camera, sign in as Security and press **Start camera**.
3. Set it back to `false` when you finish. When it is off, the page answers 404.

Browsers only allow the camera on `127.0.0.1`, `localhost` or HTTPS, so the online version needs HTTPS.

## Database commands

Run these from the project folder.

| What | Command | Your data |
|---|---|---|
| Start | `docker compose up -d` | kept |
| Stop | `docker compose stop` | kept |
| Status | `docker compose ps` | kept |
| **Reset** | `docker compose down -v` | ⚠️ **DELETES ALL DATA** (demo and test databases) |

> ⚠️ **Warning:** `docker compose down -v` permanently deletes the database volume. Use it only when you want to start from zero. Afterwards, run `docker compose up -d`, `alembic upgrade head` and `python -m scripts.seed_demo_users` again.

The database listens only on `127.0.0.1` (this laptop). If port 5432 is already used, change `DB_PORT` in `.env` and run `docker compose up -d` again.

The test database is created automatically **only when the volume is first created**. If tests fail with "database campus_test does not exist", create it once:

```powershell
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" "$POSTGRES_TEST_DB"'
```

## Login rules (summary)

- Website 1 signs in at `POST /auth/campus/login`, Website 2 at `POST /auth/safety/login`. Each accepts only its own roles.
- A wrong email, wrong password, inactive account or wrong website all give the same answer: "Invalid email or password".
- 5 failed attempts for the same email and IP within 15 minutes block further tries for a while.
- A session ends after 30 minutes without activity, or after 12 hours in total.
- There is no public sign-up. Accounts come from the seed script.
