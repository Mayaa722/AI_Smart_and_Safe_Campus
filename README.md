# AI Smart & Safe Campus: Backend

One FastAPI backend for two websites:

- **Website 1 (campus):** Student, Professor, Therapist
- **Website 2 (safety):** Security, Clinic

Step 1 contains the project setup, the `core` database schema (users, roles, audit log, sessions), login and role checks.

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
