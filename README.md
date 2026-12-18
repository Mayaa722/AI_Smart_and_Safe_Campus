# AI Smart & Safe Campus: Backend

One FastAPI backend for two websites:

- **Website 1 (campus):** Student, Professor, Therapist
- **Website 2 (safety):** Security, Clinic

So far: project setup, login and roles (step 1), the Safety module: incidents, campus alerts, clinic requests (step 2A), uploaded videos with the fire/smoke model (step 2B), the live browser camera (step 2C) and EXPERIMENTAL violence detection on uploaded videos (step 2D). The Education module: lectures, AI summaries and explanations, tutor and practice quizzes. The Well-being module: the Bloom chat, check-ins, consent and therapist alerts.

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
