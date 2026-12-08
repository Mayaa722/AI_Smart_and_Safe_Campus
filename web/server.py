"""SmartCampus web back end: a small JSON API over the smartcampus pipeline, plus the static front end.

Run:  ..\\.venv\\Scripts\\python.exe web\\server.py      then open http://localhost:8000
Opening the page makes no model calls; asking, summarizing, making a quiz and uploading do.

Model calls take seconds to minutes, so every such request starts a job and returns its id at once;
the page polls /api/jobs/<id>. Jobs run one at a time (a single demo user; the search index and the
quota ledger are not built for concurrent writers). Quiz answer keys never leave the server before grading.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import FileResponse, JSONResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402
from starlette.staticfiles import StaticFiles  # noqa: E402

from smartcampus.checks import CITATION, SLIDE_ID, inline_citations  # noqa: E402
from smartcampus.config import RUNS_DIR, load_models, load_settings  # noqa: E402
from smartcampus.features import bank as quiz_bank  # noqa: E402
from smartcampus.features import quiz as quiz_feature  # noqa: E402
from smartcampus.features.explain import MODES, ExplanationSession, answer, quiz_followup_session  # noqa: E402
from smartcampus.features.summary import summarize  # noqa: E402
from smartcampus.lecture import Lecture  # noqa: E402
from smartcampus.llm import QuotaExceeded  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
LECTURES = RUNS_DIR / "lectures"
SETTINGS = load_settings()

_lectures: dict[str, Lecture] = {}
_sessions: dict[str, ExplanationSession] = {}
_quizzes: dict[str, dict] = {}       # quiz_id -> full quiz (with keys), server side only
_jobs: dict[str, dict] = {}
_worker = ThreadPoolExecutor(max_workers=1)
_load_lock = threading.Lock()


# ---------------- helpers ----------------
def lecture(doc_id: str) -> Lecture:
    if not re.fullmatch(r"[0-9a-f]{12}", doc_id or "") or not (LECTURES / doc_id / "document.json").exists():
        raise LookupError("Unknown lecture.")
    with _load_lock:
        if doc_id not in _lectures:
            _lectures[doc_id] = Lecture.load(doc_id, SETTINGS)
        return _lectures[doc_id]


def page_ref(lec: Lecture, source_id: str) -> dict:
    try:
        p = lec.page(source_id)
    except StopIteration:
        return {"id": source_id, "page": int(source_id.split(":p")[1]), "title": ""}
    return {"id": source_id, "page": p["page"], "title": (p.get("title") or "")[:80]}


def render_citations(text: str) -> str:
    """[id:p4, id:p5] -> ⟦4,5⟧ ; the front end turns these markers into slide chips."""
    return CITATION.sub(lambda m: "⟦" + ",".join(i.split(":p")[1] for i in SLIDE_ID.findall(m.group(0))) + "⟧",
                        text or "")


def sources(lec: Lecture, text: str, extra: list[str] | None = None) -> list[dict]:
    ids = list(dict.fromkeys(inline_citations(text or "") + list(extra or [])))
    return sorted((page_ref(lec, i) for i in ids if i.startswith(lec.doc_id)), key=lambda r: r["page"])


def grounded(status: str) -> str:
    """verified / unchecked (checks off) / unconfirmed (a check could not confirm part of it)."""
    if status in ("unreviewed", "unscored"):
        return "unconfirmed"
    return "unchecked" if status == "unchecked" else "verified"


def options(body: dict) -> dict:
    version = body.get("version") if body.get("version") in ("A", "B") else SETTINGS.get("prompt_version", "A")
    return {"version": version, "verify": bool(body.get("verify", False))}


def turn_view(lec: Lecture, turn: dict) -> dict:
    out = turn.get("output")
    if out is None:
        return {"message": turn["message"], "mode": turn["mode"], "error": turn.get("error") or "No answer was returned."}
    return {"message": turn["message"], "mode": turn["mode"], "answer": render_citations(out["answer"]),
            "follow_up": out.get("follow_up"), "status": grounded(turn["status"]),
            "sources": sources(lec, out["answer"], out.get("citations"))}


def summary_view(lec: Lecture, record: dict, created: str | None = None) -> dict:
    out = record.get("output")
    if out is None:
        return {"error": (record.get("generation") or {}).get("error") or "The summary could not be created."}
    return {"body": render_citations(out["body"]), "raw": CITATION.sub("", out["body"]),
            "uncertainties": out.get("uncertainties", []), "status": grounded(record["status"]),
            "version": record.get("version"), "created": created,
            "sources": sources(lec, out["body"], out.get("citations"))}


def quiz_view(quiz: dict, source: str) -> dict:
    _quizzes[quiz["quiz_id"]] = quiz
    return {"quiz_id": quiz["quiz_id"], "questions": quiz_feature.student_view(quiz), "source": source,
            "topic": quiz.get("topic"), "withheld": len(quiz.get("withheld") or []),
            "requested": quiz.get("requested")}


def saved(lec: Lecture, kind: str, version: str, ok) -> tuple[dict, str] | None:
    """Newest saved output of this kind and prompt version that passes `ok` (so demos can open instantly)."""
    for path in sorted((lec.folder / "outputs").glob(f"{kind}_*.json"), reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if record.get("version") == version and ok(record):
            stamp = path.stem.split("_", 1)[1][:15]
            return record, datetime.strptime(stamp, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).isoformat()
    return None


def body_of(request_json) -> dict:
    return request_json if isinstance(request_json, dict) else {}


# ---------------- jobs ----------------
def start_job(kind: str, work) -> dict:
    job = {"id": uuid.uuid4().hex[:12], "kind": kind, "state": "queued", "progress": [], "result": None, "error": None}
    _jobs[job["id"]] = job

    def run():
        job["state"] = "running"
        try:
            job["result"] = work(lambda msg: job["progress"].append(str(msg)))
            job["state"] = "done"
        except QuotaExceeded as exc:
            job.update(state="error", error=f"Daily model limit reached: {exc}")
        except (ValueError, LookupError) as exc:
            job.update(state="error", error=str(exc))
        except Exception as exc:  # noqa: BLE001 - shown to the user, full trace in the console
            traceback.print_exc()
            job.update(state="error", error=f"Something went wrong ({type(exc).__name__}).")

    _worker.submit(run)
    return {"job_id": job["id"]}


async def get_job(request: Request):
    job = _jobs.get(request.path_params["job_id"])
    if job is None:
        return JSONResponse({"error": "Unknown job."}, 404)
    return JSONResponse({k: job[k] for k in ("state", "progress", "result", "error")})


# ---------------- lectures ----------------
async def list_lectures(request: Request):
    items = []
    for doc in LECTURES.glob("*/document.json"):
        try:
            d = json.loads(doc.read_text(encoding="utf-8"))
            items.append({"id": d["doc_id"], "name": d["name"], "pages": d["page_count"],
                          "added": doc.stat().st_mtime})
        except (OSError, ValueError, KeyError):
            continue
    items.sort(key=lambda d: d["name"].lower())
    return JSONResponse({"lectures": items, "models": list(load_models()),
                         "generator": SETTINGS["models"]["generator"],
                         "version": SETTINGS.get("prompt_version", "A"), "modes": list(MODES)})


async def lecture_info(request: Request):
    lec = lecture(request.path_params["doc_id"])
    version = request.query_params.get("version", SETTINGS.get("prompt_version", "A"))
    bank = quiz_bank.status(lec, version)
    pages = [{"page": p["page"], "title": (p.get("title") or "")[:90], "section": p.get("section", ""),
              "type": p.get("slide_type", ""), "has_image": bool(p.get("image"))} for p in lec.document["pages"]]
    sections = list(dict.fromkeys(p["section"] for p in pages if p["section"]))
    last_summary = saved(lec, "summary", version, lambda r: r.get("output") is not None)
    last_quiz = saved(lec, "quiz", version, lambda r: len(r.get("questions") or []) >= 3)
    return JSONResponse({
        "id": lec.doc_id, "name": lec.name, "page_count": lec.document["page_count"], "pages": pages,
        "sections": sections, "warnings": lec.document.get("warnings", []),
        "bank": {"ready": bank["ready"], "served": bank.get("served", 0)},
        "saved_summary": summary_view(lec, *last_summary) if last_summary else None,
        "saved_quiz": {"questions": len(last_quiz[0]["questions"]), "created": last_quiz[1],
                       "topic": last_quiz[0].get("topic")} if last_quiz else None})


async def page_detail(request: Request):
    lec = lecture(request.path_params["doc_id"])
    n = int(request.path_params["n"])
    if not 1 <= n <= lec.document["page_count"]:
        return JSONResponse({"error": "No such page."}, 404)
    p = lec.document["pages"][n - 1]
    desc = p.get("description") or {}
    return JSONResponse({"page": n, "title": p.get("title", ""), "section": p.get("section", ""),
                         "type": p.get("slide_type", ""), "text": p.get("text", ""), "tables": p.get("tables", []),
                         "description": desc.get("description"), "has_image": bool(p.get("image"))})


async def page_image(request: Request):
    lec = lecture(request.path_params["doc_id"])
    n = int(request.path_params["n"])
    if not 1 <= n <= lec.document["page_count"]:
        return JSONResponse({"error": "No such page."}, 404)
    image = Path(lec.document["pages"][n - 1].get("image") or "")
    if not image.is_file() or lec.folder.resolve() not in image.resolve().parents:
        return JSONResponse({"error": "No image for this page."}, 404)
    return FileResponse(image, headers={"Cache-Control": "max-age=86400"})


async def upload(request: Request):
    name = Path(request.query_params.get("name", "")).name
    if not name.lower().endswith((".pdf", ".pptx", ".docx")):
        return JSONResponse({"error": "Upload a PDF, PPTX or DOCX file."}, 400)
    data = await request.body()
    if not data or len(data) > 100 * 1024 * 1024:
        return JSONResponse({"error": "The file is empty or larger than 100 MB."}, 400)

    def work(progress):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / name
            path.write_bytes(data)
            lec = Lecture.from_file(path, SETTINGS, name, progress=progress)
        progress("Building the search index (first time only)")
        lec.retriever.index.collection
        _lectures[lec.doc_id] = lec
        return {"id": lec.doc_id, "name": lec.name}

    return JSONResponse(start_job("upload", work))


# ---------------- features ----------------
async def ask(request: Request):
    body = body_of(await request.json())
    lec = lecture(body.get("lecture"))
    message = (body.get("message") or "").strip()
    mode = body.get("mode") if body.get("mode") in MODES else "direct"
    if not message:
        return JSONResponse({"error": "Write a question first."}, 400)
    session = _sessions.get(body.get("session_id") or "")
    if session is None:
        session = ExplanationSession()
        _sessions[session.session_id] = session
    opts = options(body)

    def work(progress):
        progress("Finding the relevant slides and writing an answer")
        turn = answer(lec, session, message, mode, opts["version"], opts["verify"])
        return {"session_id": session.session_id, "turn": turn_view(lec, turn)}

    return JSONResponse(start_job("ask", work))


async def make_summary(request: Request):
    body = body_of(await request.json())
    lec = lecture(body.get("lecture"))
    opts = options(body)

    def work(progress):
        progress("Reading the whole lecture and writing the summary")
        record = summarize(lec, opts["version"], opts["verify"])
        return summary_view(lec, record, datetime.now(timezone.utc).isoformat())

    return JSONResponse(start_job("summary", work))


async def make_quiz(request: Request):
    body = body_of(await request.json())
    lec = lecture(body.get("lecture"))
    opts = options(body)
    n = max(3, min(30, int(body.get("n") or SETTINGS["quiz"]["default_questions"])))
    topic = (body.get("topic") or "").strip() or None
    source = body.get("source", "new")

    def work(progress):
        if source == "saved":
            found = saved(lec, "quiz", opts["version"], lambda r: len(r.get("questions") or []) >= 3)
            if not found:
                raise ValueError("No ready-made quiz for this lecture yet. Write a new one.")
            quiz = dict(found[0], quiz_id=uuid.uuid4().hex[:12])
            quiz_feature._balance_positions([{"question": q} for q in quiz["questions"]],
                                            seed=int(quiz["quiz_id"][:6], 16))
            return quiz_view(quiz, "saved")
        if quiz_bank.status(lec, opts["version"])["ready"]:
            return quiz_view(quiz_bank.draw(lec, n, topic), "bank")
        progress("Writing questions from the slides" + (" and checking each one" if opts["verify"] else ""))
        return quiz_view(quiz_feature.generate(lec, n, opts["version"], topic, opts["verify"]), "new")

    return JSONResponse(start_job("quiz", work))


async def grade_quiz(request: Request):
    quiz = _quizzes.get(request.path_params["quiz_id"])
    if quiz is None:
        return JSONResponse({"error": "This quiz has expired. Start a new one."}, 404)
    body = body_of(await request.json())
    lec = lecture(body.get("lecture"))
    try:
        result = quiz_feature.grade(quiz, body.get("answers") or [])
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, 400)
    items = []
    for item, q in zip(result["items"], quiz["questions"]):
        items.append({"number": item["number"], "stem": q["stem"], "options": q["options"], "chosen": item["chosen"],
                      "correct": item["correct"], "answer_index": item["answer_index"],
                      "explanation": render_citations(item["explanation"]),
                      "why_wrong": render_citations(item["why_your_choice_is_wrong"] or "") or None,
                      "bloom": item["bloom_level"], "sources": sources(lec, item["explanation"], item["citations"])})
    return JSONResponse({"score": result["score"], "total": result["total"], "items": items})


async def quiz_followup(request: Request):
    quiz = _quizzes.get(request.path_params["quiz_id"])
    body = body_of(await request.json())
    number = int(body.get("number") or 0)
    if quiz is None or not 1 <= number <= len(quiz["questions"]):
        return JSONResponse({"error": "Unknown quiz question."}, 404)
    session = quiz_followup_session(quiz["questions"][number - 1], body.get("chosen"))
    _sessions[session.session_id] = session
    return JSONResponse({"session_id": session.session_id})


def api(handler):
    async def wrapped(request: Request):
        try:
            return await handler(request)
        except LookupError as exc:
            return JSONResponse({"error": str(exc)}, 404)
        except (ValueError, json.JSONDecodeError) as exc:
            return JSONResponse({"error": str(exc) or "Bad request."}, 400)
    return wrapped


async def index(request: Request):
    return FileResponse(STATIC / "index.html")


app = Starlette(routes=[
    Route("/", index),
    Route("/api/lectures", api(list_lectures)),
    Route("/api/lectures/{doc_id}", api(lecture_info)),
    Route("/api/lectures/{doc_id}/pages/{n:int}", api(page_detail)),
    Route("/api/lectures/{doc_id}/pages/{n:int}/image", api(page_image)),
    Route("/api/upload", api(upload), methods=["PUT"]),
    Route("/api/ask", api(ask), methods=["POST"]),
    Route("/api/summary", api(make_summary), methods=["POST"]),
    Route("/api/quiz", api(make_quiz), methods=["POST"]),
    Route("/api/quiz/{quiz_id}/grade", api(grade_quiz), methods=["POST"]),
    Route("/api/quiz/{quiz_id}/followup", api(quiz_followup), methods=["POST"]),
    Route("/api/jobs/{job_id}", api(get_job)),
    Mount("/static", StaticFiles(directory=STATIC), name="static"),
])

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"SmartCampus is running: open http://localhost:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
