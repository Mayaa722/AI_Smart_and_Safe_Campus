# AI Smart & Safe Campus — Frontend + Backend Demo Guide

> **Status: Work in Progress (Not Finished Yet)**
>
> This branch (`frontend-backend-demo`) branches directly off `Backend1_ALL` with **zero changes to the backend** and adds the initial working **React + TypeScript + Vite** frontends for both websites (`frontend/campus` and `frontend/safety`).
>
> **It is NOT finished yet and still needs work before the final GRAD I demo**, including:
> - Merging `Mohamed_Montasser` (PR #5 — optimized GPU Education retrieval & request management) into the unified backend once approved.
> - Configuring cloud API keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`) and running `search_service` (`:8200`) to test Education AI & Bloom live.
> - Adding a frontend CI job (`npm ci`, lint, build) to `.github/workflows/tests.yml`.
> - Full end-to-end manual testing and UI polish across all 5 roles (Student, Professor, Therapist, Security, Clinic).
> - GRAD II features are currently static placeholders marked with a top-right **`Coming soon`** badge.

---

## 1. Architecture Overview

One FastAPI backend (`:8000`) + Safety AI microservice (`:8100`) serving two websites **on one address, with one sign-in page**. Everybody signs in at `http://localhost:5173`, and the account decides which page opens:

| Website | Folder | Local URL | Roles | Login Route | WebSocket |
|---|---|---|---|---|---|
| **Campus** (Education + Well-being) | `frontend/campus` | `http://localhost:5173` | Student, Professor, Therapist | `POST /auth/login` | `/ws/campus` |
| **Safety** (Operations + Clinic) | `frontend/safety` | `http://localhost:5173/safety/` | Security, Clinic | `POST /auth/login` | `/ws/safety`, `/ws/safety/camera` |

Both Vite dev servers proxy `/api/*` → `http://127.0.0.1:8000` and `/ws/*` → `ws://127.0.0.1:8000`, so no backend CORS changes are required for local testing.

---

## 2. Prerequisites (Windows)

- **Python 3.12+**
- **Node.js 20+** and **npm**
- **Docker Desktop** (running PostgreSQL 16.16)

---

## 3. Clone Only This Branch (No Datasets)

Do **not** run a plain `git clone` (the full repository is ~554 MB because other branches contain datasets). Use a single-branch shallow clone (~1 MB):

```powershell
git clone --single-branch --depth 1 -b frontend-backend-demo https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git campus-demo
cd campus-demo
```

---

## 4. Download Required Safety AI Models (No Datasets)

Download only the 6 model files (~72 MB total) into `%USERPROFILE%\.smart_campus\models\`:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.smart_campus\models\studentA_best_openvino_model","$env:USERPROFILE\.smart_campus\models\violence" | Out-Null

# Fire & Smoke OpenVINO model (from fire-smoke/inference-demo)
curl.exe -fL "https://raw.githubusercontent.com/Mayaa722/AI_Smart_and_Safe_Campus/fire-smoke/inference-demo/safety_ai/fire_smoke/Yolo_Fire_inference/models/config.json" -o "$env:USERPROFILE\.smart_campus\models\config.json"
curl.exe -fL "https://raw.githubusercontent.com/Mayaa722/AI_Smart_and_Safe_Campus/fire-smoke/inference-demo/safety_ai/fire_smoke/Yolo_Fire_inference/models/studentA_best_openvino_model/metadata.yaml" -o "$env:USERPROFILE\.smart_campus\models\studentA_best_openvino_model\metadata.yaml"
curl.exe -fL "https://raw.githubusercontent.com/Mayaa722/AI_Smart_and_Safe_Campus/fire-smoke/inference-demo/safety_ai/fire_smoke/Yolo_Fire_inference/models/studentA_best_openvino_model/studentA_best.xml" -o "$env:USERPROFILE\.smart_campus\models\studentA_best_openvino_model\studentA_best.xml"
curl.exe -fL "https://raw.githubusercontent.com/Mayaa722/AI_Smart_and_Safe_Campus/fire-smoke/inference-demo/safety_ai/fire_smoke/Yolo_Fire_inference/models/studentA_best_openvino_model/studentA_best.bin" -o "$env:USERPROFILE\.smart_campus\models\studentA_best_openvino_model\studentA_best.bin"

# Violence model: not in git. Get CrowdViolenceModel_Final.zip from Youssef and follow README, "Violence on uploaded videos".
# YOLO11n people counter (from violence-and-crowd-changes)
curl.exe -fL "https://raw.githubusercontent.com/Mayaa722/AI_Smart_and_Safe_Campus/violence-and-crowd-changes/changes/models/yolo11n.pt" -o "$env:USERPROFILE\.smart_campus\models\violence\yolo11n.pt"
```

---

## 5. Configure `.env` and Start the Backend

1. Copy `.env.example` to `.env` (never commit `.env`) and fill in:
   - `POSTGRES_PASSWORD`
   - `SAFETY_SERVICE_KEY` and `SEARCH_SERVICE_KEY` (any random strings)
   - `WELLBEING_ENCRYPTION_KEY` (generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`)
   - `DEMO_PASSWORD_STUDENT`, `DEMO_PASSWORD_PROFESSOR`, `DEMO_PASSWORD_THERAPIST`, `DEMO_PASSWORD_SECURITY`, `DEMO_PASSWORD_CLINIC`
   - *(Optional for live LLM features)* `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`

2. Start PostgreSQL (make sure **Docker Desktop** is running):
```powershell
docker compose up -d
```

3. Set up the main backend, run migrations, seed demo users, and start FastAPI (Terminal 1):
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m scripts.seed_demo_users
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Verify at `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/docs`.

---

## 6. Start the Safety AI Service (Terminal 2)

```powershell
$v = "$env:USERPROFILE\.smart_campus\venvs\safety_service"
python -m venv $v
& "$v\Scripts\python.exe" -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r safety_service\requirements.txt

# One-time export of the people counter to OpenVINO
cd safety_service
& "$v\Scripts\python.exe" scripts\export_violence_model.py --people

# Run Safety AI service
& "$v\Scripts\uvicorn.exe" main:app --host 127.0.0.1 --port 8100
```
Verify at `http://127.0.0.1:8100/health`. *(Tip: set `OV_DEVICE=cpu` in `.env` if Intel GPU OpenVINO startup compilation is slow on your laptop.)*

---

## 7. Start Both Frontends (Terminals 3 & 4)

**Website 1 — Campus and the sign-in page (`http://localhost:5173`):**
```powershell
cd frontend\campus
npm install
npm run dev
```

**Website 2 — Safety (open it at `http://localhost:5173/safety/`; the campus server passes it on from port 5174):**
```powershell
cd frontend\safety
npm install
npm run dev
```

---

## 8. Demo Accounts

Use the `DEMO_PASSWORD_*` values you set in your local `.env`:

| Role | Email | Website |
|---|---|---|
| Student | `student@campus.test` | `http://localhost:5173` |
| Professor | `professor@campus.test` | `http://localhost:5173` |
| Therapist | `therapist@campus.test` | `http://localhost:5173` |
| Security | `security@campus.test` | `http://localhost:5173` |
| Clinic | `clinic@campus.test` | `http://localhost:5173` |

The sign-in page has a button for each demo account. In the demo on the presenter's laptop one click signs in; anywhere else it fills in the email and you type the password.

**If your database already has `0010_incident_clip`** (made with the `Safety_UI` branch): the recordings table is now `0017_incident_clip`, after the Education and Well-being changes. Use a new database, or on your own test database set `alembic_version` to `0009_course_management`, run `alembic upgrade 0016_study_timer`, then `alembic stamp 0017_incident_clip`.

---

## 9. What Still Needs Work (TODO)

- [ ] Merge `Mohamed_Montasser` (PR #5 GPU Education backend) into the unified backend branch.
- [ ] Start and verify `search_service` (`:8200`) + free LLM keys for Education summaries, tutor, and quizzes.
- [ ] Add Cloudflare Workers AI credentials and verify Bloom chat + Therapist crisis alert flow end-to-end.
- [ ] Add a frontend build/lint job to `.github/workflows/tests.yml`.
- [ ] Complete manual QA and UI polish across Student, Professor, and Therapist screens.
- [ ] Retrain / tune S3D with hard negatives (e.g., dense moving street crowds and phone-filmed fights) for GRAD II.
