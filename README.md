# AI Smart & Safe Campus: Backend

One FastAPI backend for two websites:

- **Website 1 (campus):** Student, Professor, Therapist
- **Website 2 (safety):** Security, Clinic

So far: project setup, login and roles (step 1), the Safety module: incidents, campus alerts, clinic requests (step 2A), uploaded videos with the fire/smoke model (step 2B), the live browser camera (step 2C) and violence detection on uploaded videos and the live camera (step 2D). The Education module: lectures, AI summaries and explanations, tutor and practice quizzes. The Well-being module: the Bloom chat, check-ins, consent and therapist alerts.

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

It also needs the converted violence model (see "Violence on uploaded videos" below). It stops with a clear message if `SAFETY_SERVICE_KEY` is empty or model files are missing. Check it at http://127.0.0.1:8100/health.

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

## Violence on uploaded videos

> **Security checks every violence incident before anyone is alerted**, because the model can give false alarms. On 2 January 2027 we checked 25 short videos with the present model: all 7 fights were found. Of the other 18, one calm crowd was marked "Borderline, needs review", and so was one fire video before the fire rule. This is a small check, not an accuracy figure. See "Known limits" below.

Every uploaded video is also checked for violence, in the same pass as fire and smoke. The live browser camera is checked too (see "Live browser camera"). The model is MobileNetV4-MEAA from Youssef's package `CrowdViolenceModel_Final` (January 2027): it looks at the whole picture, 16 frames at a time. YOLO11n counts the people and finds groups of 3 or more people standing close together.

**One-time setup.** The model files are not in git. Get `CrowdViolenceModel_Final.zip` from Youssef, unzip it, and copy three files into a folder outside the project (the default `VIOLENCE_MODEL_DIR`). Run this from the project folder, with the path of your unzipped folder:

```powershell
$from = "D:\path\to\CrowdViolenceModel_Final\models"
$v = "$env:USERPROFILE\.smart_campus\models\violence"
New-Item -ItemType Directory -Force "$v\mnv4_meaa_openvino" | Out-Null
Copy-Item "$from\openvino_fp16\mnv4_meaa.xml", "$from\openvino_fp16\mnv4_meaa.bin" "$v\mnv4_meaa_openvino"
Copy-Item "$from\yolo11n.pt" $v
cd safety_service
& "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\python.exe" scripts\export_violence_model.py --people
```

The last command makes the people counter about 2.5 times faster. The service checks the SHA-256 of the violence model when it starts.

If you already have a database, run `alembic upgrade head` in the `backend` folder: incidents have a new `borderline` column.

**What happens with a score** (calibrated, from 0 to 1):

| Score | Result |
|---|---|
| 0.85 or higher | Violence incident with HIGH severity, at once |
| from 0.69 up to 0.85 | The first window: MEDIUM severity, "Borderline, needs review". The next window in a row: violence, HIGH severity |
| from 0.53 up to 0.69 | MEDIUM severity, "Borderline, needs review" |
| lower | Nothing |

A borderline incident that is still waiting for review becomes a normal one when a later part of the video is sure. A severity that Security changed by hand is kept.

**Few people.** With 1 person in the window only scores from 0.75 count, with 0 people only scores from 0.85. Lower scores create no incident and do not change an open one. They are only saved in the audit log (`VIOLENCE_TOO_FEW_PEOPLE`).

**Fire.** While a FIRE incident is open for the same video or camera, violence is only saved in the audit log (`VIOLENCE_SUPPRESSED_FIRE_ACTIVE`), because flames can look like fighting. Exception: two people close together and a score of 0.85 or higher.

**Crowd.** The highest people count of the video is stored. From 6 people (`CROWD_THRESHOLD`) the video is shown as crowded. A crowd is never an incident.

All these numbers are settings in `.env.example`.

**The older models are kept as a backup**, each with its own files in the same folder. Set `VIOLENCE_MODEL` in `.env` **and** the five numbers shown for that model in `.env.example`. Their scores mean something else, so the new numbers do not fit them.

S3D (`VIOLENCE_MODEL=s3d`), from the `violence-and-crowd-changes` branch:

```powershell
git fetch origin violence-and-crowd-changes
foreach ($f in "s3d_kinetics_violence_best.pth", "yolo11n.pt") { cmd /c "git show origin/violence-and-crowd-changes:changes/models/$f > `"$v\$f`"" }
cd safety_service
& "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\python.exe" scripts\export_violence_model.py
```

Exp C (`VIOLENCE_MODEL=expC`), from the `violence-and-crowd` branch:

```powershell
git fetch origin violence-and-crowd
cmd /c "git show origin/violence-and-crowd:Models/FGN_VICREG_RUCF101/expC_ssl_rucf101_finetune_best.pth > `"$v\expC_ssl_rucf101_finetune_best.pth`""
cmd /c "git show origin/violence-and-crowd:Models/YOLO_PERSON_DETECTION/yolov8n_spatial_gate_ultralytics2023_104fps.pt > `"$v\yolov8n_spatial_gate_ultralytics2023_104fps.pt`""
```

### Compare the scores with the research notebook

`violence_scores.py` scores a folder of videos and prints the video name, raw score, calibrated score, people count and final state. It only reads the videos and needs no database, backend or `.env`.

1. Get the branch: `git clone -b Backend1_ALL https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git`, then `cd AI_Smart_and_Safe_Campus`.
2. Create the service's Python environment (see "Safety AI service" above).
3. Copy and convert the violence model (the commands above).
4. Run the script:

```powershell
cd safety_service
$py = "$env:USERPROFILE\.smart_campus\venvs\safety_service\Scripts\python.exe"
& $py scripts\violence_scores.py D:\path\to\videos --csv scores.csv
```

- By default it scores one window from the middle of each video, like the notebook, so these are the numbers to compare.
- `--windows` scores all windows with the rules of the app. The fire rule needs the backend, so it is not included.
- `--model s3d` and `--model expC` use the older models with their own rules.
- `--device cuda` uses the GPU in half precision like the notebook. It needs a CUDA build of torch.
- "model alone" ignores the people rule. "notebook state" is N, F, LPG, LVG or UNKNOWN. "final state" is what the app does.

### Known limits

The numbers below were measured with S3D, before the present model.

- **False alarms.** On our 50 fire test videos, checking every window as the app does, 17 videos reach a violence alert before the fire rule, and 7 after it (plus 1 borderline). We looked at those 7: one shows a wrestling fight, the other 6 show no fight, for example a press interview and a rescue team.
- **The middle window looks better than the app.** Scoring only the middle window, the new model gives violence for 1 of the 50 videos, the old model for 30. More windows mean more chances of a false alarm, so long videos are worse.
- **Only 7 fight clips tested by us (all found).** That is too few for an accuracy figure. The accuracy numbers on the `violence-and-crowd-changes` branch are the model author's own.
- **Fights can be missed.** In those numbers, one of the two fight test sets has fewer than half of its fights found.

### Choices to check

The model, the preprocessing and the group rule are copied into `safety_service/violence_mnv4.py`. These choices are ours:

1. **A new window every 2 seconds**, plus a last one that ends on the last frame. The package starts one every second, which is too much for a laptop without an NVIDIA GPU. So the second window in a row comes about 2 seconds later. For the same reason live scores are not smoothed: with 2 seconds between windows it would only delay an alert.
2. **Borderline scores (0.53 to 0.69, or one window alone up to 0.85) go to Security**, clearly marked. The package only logs them.
3. **People are counted on full-size frames** (frames 1, 6, 11 and 16 of the window), using the highest count. The package uses smaller frames on a CPU.
4. **The last window can overlap the one before it.** If they are less than half a second apart, they do not count as two windows.
5. **Length unknown or wrong.** If a video ends inside a window, missing frames repeat the last one, and the window counts only if at least half of its frames were read.
6. **Converting S3D** uses `torch.export`, because new PyTorch versions cannot trace models any more. The result is the same model.

## Live browser camera

Security can use the browser's camera for live fire, smoke and violence detection. The browser sends JPEG frames to `/ws/safety/camera`, the backend passes them to the Safety AI service, and the boxes come back live. Detections become incidents for that camera, with the same rules as every other detection.

- **Rate:** at most 8 frames per second (`LIVE_MAX_FPS`), because the violence model needs 7.5. Only the newest frame waits for the model, and older ones are dropped, so there is no growing delay.
- **Violence:** the same frames, model and rules as uploads. A new 2-second window starts every 2 seconds, in the background, so the fire and smoke boxes never wait for it. With fewer than 12 different frames in a window it is not checked, and the page says so. If a video is being checked at the same time, the live camera goes first.
- **One user at a time** per camera. A second user gets a clear message.
- **Sessions:** sending frames is not user activity. The camera stops within a minute after the session expires or the user signs out.

**Try it with the DEV TEST PAGE (not the real frontend):**

1. Set `DEV_TEST_PAGE=true` in `.env`, then start the backend and the Safety AI service.
2. Open http://127.0.0.1:8000/dev/live-camera, sign in as Security and press **Start camera**.
3. Set it back to `false` when you finish. When it is off, the page answers 404.

Browsers only allow the camera on `127.0.0.1`, `localhost` or HTTPS, so the online version needs HTTPS.

## Education module (Website 1)

Professors upload a lecture (PDF, PPTX or DOCX), and the AI writes a summary or explains a topic from it. Nothing reaches students until the professor approves and publishes it. Students read published content, ask the tutor and make practice quizzes.

Three parts work together:

| Part | Folder | What it does |
|---|---|---|
| Backend | `backend/app/education` | access rules, database, review and publishing, grading |
| Lecture AI | `smartcampus` | reads slides, writes summaries, explanations, tutor answers and quizzes, checks them |
| Search service | `search_service` | finds the slides that match a question: bge-m3 + keyword search, then a reranker |

**Settings in `.env`:** `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` (free keys) and `SEARCH_SERVICE_KEY` (any long random text). `AI_DAILY_CALL_LIMIT` is our own stop for real AI calls in 24 hours, retries included. Every real call is logged with its time, provider, model and task in `ai_calls.jsonl` in the `runs` folder of `EDUCATION_DIR`, never with a key or a question.

| Job | Model | Provider |
|---|---|---|
| Write, describe slide images, find concepts | gemini-3.5-flash-lite | Gemini |
| Check facts against the slides | openai/gpt-oss-120b | Groq |
| Solve quiz questions a second time | nvidia/nemotron-3.5-super-vl:free | OpenRouter |

**One-time setup of the search service.** It has its own Python environment. The two search models (about 4.5 GB) download by themselves the first time it starts. Set `SEARCH_MODELS_DIR` first if they should go to another disk:

```powershell
$v = "$env:USERPROFILE\.smart_campus\venvs\search_service"
py -3.12 -m venv $v
& "$v\Scripts\python.exe" -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r search_service\requirements.txt
```

**Run it** in its own PowerShell window while the backend is running. It needs about 5 GB of free memory, or about half with `SEARCH_LOW_MEMORY=true`, which loads the same models in half precision. Both are slow on a laptop with little free memory: in our test one search of a 4-page lecture took 147 seconds in half precision, and 63 to 78 seconds at full precision with a special test start that reads the models straight from disk. The normal start at full precision ran out of memory there. Close other programs first:

```powershell
cd search_service
& "$env:USERPROFILE\.smart_campus\venvs\search_service\Scripts\Activate.ps1"
uvicorn main:app --host 127.0.0.1 --port 8200
```

**How it works:**
1. `python -m scripts.seed_demo_users` also creates the course DEMO101 with the demo professor and student in it.
2. Requests that use AI answer at once with a `job_id`. Ask `GET /education/jobs/{job_id}` until its state is DONE or FAILED. One AI request runs at a time.
3. The professor uploads a file of at most 50 MB (`POST /education/professor/lectures/{id}/materials`). When it is READY, they ask for a SUMMARY, or an EXPLANATION of a topic they type. A second AI model checks the text against the slides. Text that fails the check is not saved.
4. `approve`, then `publish`. `reject` also takes published content back.
   Enrolled students can then open the lecture file too (`GET /education/student/files/{id}`), but only the file the published content was made from. They get a copy without speaker notes, hidden slides and comments (PPTX) or comments (DOCX). A PDF is sent as it is. The stored original never changes. The AI does not read speaker notes or hidden slides either, and counts slides as students see them.
5. The tutor has four modes: DIRECT, HINT, SOCRATIC and PRACTICE. A chat is private to the student, who can delete it.
6. A practice quiz is sent without its answers. After submitting, the student sees the correct answers and explanations of their own quiz only. Concepts with less than 60% correct answers are shown as weak, each with the section of the published summary or explanation to read again, or a note that nothing published covers it.

**Known limits:**
- The extra AI checks are off for practice quizzes (`PRACTICE_AI_CHECKS`) and the tutor (`TUTOR_AI_CHECKS`), because each check uses free calls. A practice question can therefore be wrong.
- PPTX and DOCX files are read as text only. Images in them are not described yet. PDF images are.
- Checking facts is slow: Groq's free tier takes small requests only, so a text is checked in pieces, about one per minute. Sentences about the same slides share one request. A summary of 4 dense pages needs 6 requests, plus one more for each request where a quote was not word for word. In our test that made 10 requests in 8 minutes.
- The fact check can miss a mistake, so the professor must read the text before publishing. In our test it accepted "human review" where the slide describes an AI reviewer.
- Not removed from the students' copy: tracked changes and hidden text in DOCX, data behind charts, embedded files, and comments in PDF.
- AI requests are kept in memory. After a backend restart an unfinished request must be started again.

**Tests** use a fake AI and a fake search, so they need no keys, models or internet. The Education tests run with the backend tests. The search service and lecture AI tests run with:

```powershell
cd search_service
& "$env:USERPROFILE\.smart_campus\venvs\search_service\Scripts\python.exe" -m pytest
```

## Well-being module (Website 1)

Bloom (the support chat), mood and stress check-ins, five consent switches, and crisis alerts for the therapist. The code is in `backend/app/wellbeing`. A full overview is in `WELLBEING_REPORT.md`.

**Settings in `.env`:**

| Name | What it is |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | From your Cloudflare account. The token needs the Workers AI permission |
| `CLOUDFLARE_MODEL` | The chat model. Empty = `@cf/openai/gpt-oss-20b` |
| `WELLBEING_ENCRYPTION_KEY` | Encrypts chats, journals, alert summaries and therapist notes. The command to create one is in `.env.example` |
| `HELP_NUMBER` | `123456` is a placeholder, always shown as "DEMO NUMBER, NOT REAL" |
| `DEMO_MODE` | With the placeholder number, the chat works only if this is `true`. Put `false` online |

> ⚠️ **Keep a safe copy of `WELLBEING_ENCRYPTION_KEY`.** If it is lost or changed, saved chats, journals, alert summaries and therapist notes can never be read again.

**How one message works:**
1. The risk check runs first, always, whatever the consent switches say.
2. If it finds possible self-harm or a threat to others, the student gets a fixed help reply at once. The chat AI is not asked.
3. If the check itself fails, the message is not treated as safe: the student gets a help reply too.
4. Otherwise Bloom answers as a listener or as a study planner.

**Consent.** `GET` and `PUT /wellbeing/student/consent`. All five switches are off at the start.

| Switch | On |
|---|---|
| `chat` | Bloom chats are saved, encrypted. Off: the chat is only in memory and is gone after 30 minutes without a message |
| `therapist` | The therapist can see alerts. Off: no alert is created, and old ones cannot be opened |
| `analysis`, `trends`, `academic` | Stored, but nothing uses them yet (GRAD II) |

**Who sees what.** Only the student sees their chats and check-ins. The therapist sees an alert with the type, level, time and a fixed summary, never chat text. Professors, other students, Security and Clinic have no access. A new alert reaches signed-in therapists on `/ws/campus` as `WELLBEING_ALERT`, with only its id.

**Not ready for real students.** The help replies and calming activities in `backend/app/wellbeing/bloom/fixed_texts.py` must first be reviewed by a counselor, and the help number must be a real one.

**Call log.** Each real AI request is logged with its time, model and task in `ai_calls.jsonl` in `WELLBEING_DIR` (default: `.smart_campus/wellbeing` in your user folder), never with a message or a key.

**Tests** use a fake AI and need no keys or internet. They run with the backend tests.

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
