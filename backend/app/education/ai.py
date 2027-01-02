"""Connects the backend to the lecture AI (smartcampus/) and to the search service.

Everything that needs an AI provider or the search service goes through this file, so the tests replace
make_llms() and search_request() and need no keys and no internet.
"""
import logging
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx2

from app.config import ROOT, settings

# Must be set before smartcampus is imported.
os.environ["SMARTCAMPUS_RUNS"] = str(Path(settings.education_dir) / "runs")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartcampus import calls  # noqa: E402
from smartcampus.checks import CITATION, SLIDE_ID, inline_citations  # noqa: E402
from smartcampus.config import (RUNS_DIR, WriterNotReady, check_writer, choose_writer, env_writer,  # noqa: E402
                                 for_this_request, load_models, load_settings, writer, writer_ready)
from smartcampus.ingest import ingest, lecture_dir, load_document  # noqa: E402
from smartcampus.lecture import Lecture as AILecture  # noqa: E402
from smartcampus.llm import Ledger, QuotaExceeded  # noqa: E402

logger = logging.getLogger(__name__)
calls.set_limit(settings.ai_daily_call_limit)


class AIError(Exception):
    """Something the user can be told: limit reached, service not running, answer not usable."""


LIMIT_REACHED = "The free daily AI limit is reached. Please try again tomorrow."
PAID_LIMIT_REACHED = "The daily limit of paid calls is reached. Use free, or try again tomorrow."


def friendly(error: str | None) -> str:
    """Turns a provider error into a message for the user. The details only go to the server log."""
    error = error or "no answer"
    logger.warning("AI request failed: %s", error[:120])
    if re.search(r"daily|quota|limit of \d+", error, re.I):
        return LIMIT_REACHED
    if "Missing API key" in error:
        return "The AI is not set up: an API key is missing in .env."
    return "The AI could not give a usable answer. Please try again."


# ---------- search service ----------

def search_request(method: str, path: str, body: dict) -> httpx2.Response:
    return httpx2.request(method, settings.search_service_url.rstrip("/") + path, json=body,
                          headers={"X-Service-Key": settings.search_service_key}, timeout=600)


def similarity(texts: list[str], candidates: list[str]) -> list[list[float]] | None:
    """How close in meaning each text is to each candidate, from the search service's multilingual model (Dalil's
    lit line). None when the service cannot answer: then no line is lit."""
    try:
        response = search_request("POST", "/similarity", {"texts": texts[:40], "candidates": candidates[:400]})
    except httpx2.HTTPError as error:
        logger.warning("Search service unreachable for the lit line: %s", type(error).__name__)
        return None
    if response.status_code != 200:
        logger.warning("Search service answered %s for the lit line", response.status_code)
        return None
    return response.json()["scores"]


class RemoteRetriever:
    """Same methods as smartcampus.retrieve.Retriever, answered by the search service."""

    def __init__(self, document: dict):
        self.document = document
        self.path = f"/lectures/{document['doc_id']}"

    def _send(self, method: str, path: str, body: dict) -> httpx2.Response:
        try:
            return search_request(method, path, body)
        except httpx2.HTTPError as error:
            logger.warning("Search service: %s", type(error).__name__)
            raise AIError("The search service is not available. Try again in a moment.") from None

    def index(self) -> None:
        # slide images stay here: the service only needs the text
        pages = [{k: v for k, v in page.items() if k != "image"} for page in self.document["pages"]]
        self._check(self._send("PUT", self.path, {"name": self.document["name"], "pages": pages}))

    def _ask(self, queries: list[str], top_k: int | None = None) -> dict:
        body = {"queries": queries, "top_k": top_k}
        response = self._send("POST", self.path + "/search", body)
        if response.status_code == 404:  # the service lost its data or moved: send the lecture again
            self.index()
            response = self._send("POST", self.path + "/search", body)
        return self._check(response).json()

    @staticmethod
    def _check(response: httpx2.Response) -> httpx2.Response:
        if response.status_code != 200:
            logger.warning("Search service answered %s", response.status_code)
            raise AIError("The search service could not handle this request.")
        return response

    def search(self, query: str, top_k: int | None = None) -> dict:
        return self._ask([query], top_k)

    def search_many(self, queries: list[str]) -> dict:
        return self._ask(queries)


# ---------- lectures ----------

FIND, WRITE, CHECK = "Finding the right slides", "Writing", "Checking it against the slides"
STEP_OF_ROLE = {"query": FIND, "generator": WRITE, "checker": CHECK, "solver_2": CHECK}


class _Reporting:
    """An AI model that says which step begins before every request."""

    def __init__(self, llm, report):
        self._llm, self._report = llm, report

    def __getattr__(self, name):
        return getattr(self._llm, name)

    def generate(self, *args, **kwargs):
        self._report()
        return self._llm.generate(*args, **kwargs)


class CampusLecture(AILecture):
    on_step = None  # progress(step) of the running job

    def llm(self, role: str):
        llm, step = super().llm(role), STEP_OF_ROLE.get(role)
        return _Reporting(llm, lambda: self.on_step(step)) if self.on_step and step else llm

    def save_output(self, kind: str, record: dict) -> Path:
        """Results live in the database only: no copies of answer keys or private answers on disk."""
        return Path("not-saved")


def check_ai_writer() -> str:
    """At start: the writer chosen with EDUCATION_WRITER must be able to run. With luna and no OPENAI_API_KEY the
    backend does not start, and the other writer is never used in its place."""
    try:
        name = check_writer()
    except WriterNotReady as error:  # the server then says "Application startup failed" and exits
        logger.error("%s", error)
        raise
    logger.info("Education writer: %s", name)
    return name


# ---------- AI settings (professors): free gemini or paid luna ----------

PAID_MODEL = "gpt-6-luna"
last_paid_failure: dict | None = None  # {"at", "message"}: shown in AI settings with "Use free", never acted on alone


def note_failure(reason: str, used: str | None = None) -> None:
    """A request failed while the paid writer was in use: AI settings says so."""
    global last_paid_failure
    if (used or writer()) == "luna":
        last_paid_failure = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "message": reason}


def choose(name: str) -> str:
    global last_paid_failure
    try:
        chosen = choose_writer(name)
    except WriterNotReady as error:
        raise AIError(str(error)) from None
    last_paid_failure = None
    logger.info("Education writer: %s (chosen in AI settings)", chosen)
    return chosen


students_may_choose = False  # "Let students choose Free or Paid": off at start, and off again after a restart


def set_students_may_choose(on: bool) -> None:
    global students_may_choose
    students_may_choose = on


def page_writer(requested: str | None, is_professor: bool) -> str | None:
    """A page's Free / Paid switch. None keeps AI settings. Students may ask for paid only when a professor lets
    them; a writer without its key is refused, never replaced."""
    if requested is None:
        return None
    if requested == "luna" and not is_professor and not students_may_choose:
        raise PermissionError("Only your professor can let students use Paid.")
    try:
        writer_ready(requested)
    except WriterNotReady as error:
        raise AIError(str(error)) from None
    return requested


def paid_today() -> dict:
    """Paid calls in the last 24 hours and the daily limit, from the same ledger that stops them."""
    spec = load_models().get(PAID_MODEL, {})
    ledger = Ledger(Path(RUNS_DIR) / "ledger" / f"{PAID_MODEL}.json", 1, spec.get("rpd", 0), 1,
                    spec.get("daily_reset") or "rolling")
    return {"used": ledger.day_count(ledger._load(), time.time()), "limit": spec.get("rpd", 0)}


def ai_settings() -> dict:
    """What the AI settings page shows. Key states only: never a key or any part of one."""
    from smartcampus import keycheck
    names = ("gemini", "groq", "openai", "openrouter")
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        states = dict(zip(names, pool.map(keycheck.status, names)))
    return {"writer": writer(), "default": env_writer(), "keys": states, "paid_today": paid_today(),
            "paid_failure": last_paid_failure, "students_may_choose": students_may_choose}


def choice() -> dict:
    """For the pages' Free / Paid switch: no key states, nothing secret."""
    return {"writer": writer(), "students_may_choose": students_may_choose, "paid_today": paid_today()}


def make_llms() -> dict | None:
    """None = the real models of smartcampus/settings. The tests return fake ones."""
    return None


def _open(document: dict, name: str) -> CampusLecture:
    document["name"] = name  # two uploads of the same file share one processed copy
    return CampusLecture(document, load_settings(), make_llms(), RemoteRetriever(document))


def read_file(path: Path, name: str) -> CampusLecture:
    """Reads a PDF, PPTX or DOCX into slides."""
    try:
        return _open(ingest(path, load_settings(), name), name)
    except ValueError as error:  # written for the user: password, no pages, too many pages
        logger.warning("Lecture file refused: %s", type(error).__name__)
        raise AIError(str(error)[:300]) from None
    except Exception as error:
        logger.warning("Lecture file could not be read: %s", type(error).__name__)
        raise AIError("This file could not be read. It may be damaged.") from None


def processed_folder(doc_id: str) -> Path:
    return lecture_dir(doc_id)


def open_lecture(doc_id: str, name: str) -> CampusLecture:
    try:
        return _open(load_document(doc_id), name)
    except FileNotFoundError:
        raise AIError("The processed slides are missing. The professor must process the file again.") from None


def made_by(lecture, kind: str = "text") -> dict:
    """Which writer (EDUCATION_WRITER) and which prompt made a new summary, explanation, answer ("text") or quiz."""
    s = lecture.settings
    prompt = s.get("quiz_prompt_version", s.get("prompt_version", "A")) if kind == "quiz" else s.get("prompt_version", "A")
    return {"writer": s.get("writer", "gemini"), "prompt": prompt}


# ---------- slide ids ----------

def slides_of(citations: list[str]) -> list[int]:
    """Slide ids -> slide numbers, in order."""
    return sorted({int(c.split(":p")[1]) for c in citations if SLIDE_ID.fullmatch(c)})


def readable(text: str | None) -> str:
    """"[0123456789ab:p4]" -> "[slide 4]"."""
    def show(match: re.Match) -> str:
        numbers = slides_of(SLIDE_ID.findall(match.group(0)))
        return f"[slide{'s' if len(numbers) > 1 else ''} {', '.join(map(str, numbers))}]"
    return CITATION.sub(show, text or "")


def cited(text: str, listed: list[str]) -> list[str]:
    return list(dict.fromkeys([*inline_citations(text), *listed]))
