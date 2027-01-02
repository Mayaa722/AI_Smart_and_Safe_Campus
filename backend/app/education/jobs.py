"""AI work takes seconds to minutes, so a route starts a job and returns its id; the page asks for its state.

Jobs run one at a time, which also protects the free AI limits. They are kept in memory: after a restart a job
id is unknown, and anything it had finished is in the database.
"""
import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from app.education import ai

logger = logging.getLogger(__name__)
KEEP = 500


class Busy(Exception):
    pass


@dataclass
class Job:
    user_id: uuid.UUID
    kind: str
    job_id: uuid.UUID = field(default_factory=uuid.uuid4)
    state: str = "QUEUED"  # QUEUED, RUNNING, DONE, FAILED
    about: str | None = None      # id of the file or lecture it works on, so the page can show it in the right place
    steps: tuple[str, ...] = ()   # what it does, in order
    step: int = 0                 # position in steps
    part: float = 0               # how much of this step is done, 0 to 1, when it can be counted
    detail: str | None = None     # for example "Describing slide 5 (4/12)"
    started: float | None = None
    result: dict | None = None
    error: str | None = None
    writer: str = "gemini"        # who writes, fixed when the job starts: work that started keeps its writer

    def view(self) -> dict:
        return {"job_id": str(self.job_id), "kind": self.kind, "state": self.state, "about": self.about,
                "steps": list(self.steps), "step": self.step, "part": self.part, "detail": self.detail,
                "seconds": int(time.monotonic() - self.started) if self.started else 0,
                "result": self.result, "error": self.error, "writer": self.writer}


_jobs: OrderedDict[uuid.UUID, Job] = OrderedDict()
_lock = threading.Lock()
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="education-ai")


def start(user_id: uuid.UUID, kind: str, work, on_error=None, about=None, steps: tuple[str, ...] = (),
          writer: str | None = None) -> dict:
    """work(progress) returns the result (ids and codes, never answer keys). One open job per user.
    It calls progress(step, detail) when a step begins; a detail with "(4/12)" also shows how far the step is."""
    with _lock:
        if any(j.user_id == user_id and j.state in ("QUEUED", "RUNNING") for j in _jobs.values()):
            raise Busy("Your previous request is still running. Please wait for it to finish.")
        job = Job(user_id, kind, about=about and str(about), steps=steps, writer=writer or ai.writer())
        _jobs[job.job_id] = job
        while len(_jobs) > KEEP and next(iter(_jobs.values())).state in ("DONE", "FAILED"):
            _jobs.popitem(last=False)
        view = job.view()
    _worker.submit(_run, job, work, on_error)
    return view


def _run(job: Job, work, on_error) -> None:
    def progress(step: str, detail: str | None = None) -> None:
        # never back: writing can start again after a check
        if step not in job.steps or (number := job.steps.index(step)) < job.step:
            return
        counted = re.search(r"\((\d+)/(\d+)\)", detail or "")
        job.part = (int(counted[1]) - 1) / int(counted[2]) if counted else 0
        job.step, job.detail = number, detail

    job.started, job.state = time.monotonic(), "RUNNING"
    try:
        with ai.for_this_request(job.writer):
            job.result = work(progress)
        job.state = "DONE"
        return
    except ai.AIError as error:
        reason = str(error)
    except ai.QuotaExceeded as error:
        reason = ai.friendly(f"daily limit: {error}")
        if job.writer == "luna":
            reason = ai.PAID_LIMIT_REACHED
    except Exception as error:
        # the type only: the message could contain a student's question
        logger.error("Education job %s failed: %s", job.kind, type(error).__name__)
        reason = "Something went wrong. Please try again."
    ai.note_failure(reason, job.writer)
    try:
        if on_error:
            on_error(reason)
    finally:
        job.error, job.state = reason, "FAILED"


def get(job_id: uuid.UUID, user_id: uuid.UUID) -> Job | None:
    """Only the user who started a job can see it."""
    job = _jobs.get(job_id)
    return job if job and job.user_id == user_id else None


def current(user_id: uuid.UUID) -> Job | None:
    """The open job of this user, so a page that was loaded again can continue to show it."""
    with _lock:
        return next((j for j in _jobs.values() if j.user_id == user_id and j.state in ("QUEUED", "RUNNING")), None)
