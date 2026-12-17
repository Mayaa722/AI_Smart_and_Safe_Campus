# AI Smart & Safe Campus: Backend

One FastAPI backend for two websites:

- **Website 1 (campus):** Student, Professor, Therapist
- **Website 2 (safety):** Security, Clinic

So far: project setup, login and roles (step 1), and the Safety module: incidents, campus alerts, clinic requests (step 2A), uploaded videos with the fire/smoke model (step 2B) and the live browser camera (step 2C).

## What you need (Windows)

- Python 3.12
- Docker Desktop (it runs PostgreSQL 16.16 for us)

## First-time setup

Run these in PowerShell from the project folder.

```powershell
# 1. Settings: copy the example and fill in every value
Copy-Item .env.example .env
notepad .env            # set POSTGRES_PASSWORD and the five DEMO_PASSWORD_* values

# 2. Start the database (Docker Desktop must be running)
docker compose up -d

# 3. Python environment
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 4. Create the tables, then the demo users
alembic upgrade head
python -m scripts.seed_demo_users
```

## Run the backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

The API docs open at http://127.0.0.1:8000/docs.

Demo users (passwords are the `DEMO_PASSWORD_*` values in your `.env`):

| Role | Email | Website |
|---|---|---|
| Student | student@campus.test | campus |
| Professor | professor@campus.test | campus |
| Therapist | therapist@campus.test | campus |
| Security | security@campus.test | safety |
| Clinic | clinic@campus.test | safety |

## Run the tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
```

The tests use the separate database `campus_test`. They empty it on every run and never touch your demo data in `campus`.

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

It stops with a clear message if `SAFETY_SERVICE_KEY` is empty or the model files are missing. Check it at http://127.0.0.1:8100/health.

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
