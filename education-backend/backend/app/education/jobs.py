"""AI work takes seconds to minutes, so a route starts a job and returns its id; the page asks for its state.

Jobs run one at a time, which also protects the free AI limits. They are kept in memory: after a restart a job
id is unknown, and anything it had finished is in the database.
"""
import logging
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from app.education import ai
from smartcampus.request_journal import DispatchBlocked, job_scope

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
    progress: str | None = None
    result: dict | None = None
    error: str | None = None

    def view(self) -> dict:
        return {"job_id": str(self.job_id), "kind": self.kind, "state": self.state, "progress": self.progress,
                "result": self.result, "error": self.error}


_jobs: OrderedDict[uuid.UUID, Job] = OrderedDict()
_lock = threading.Lock()
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="education-ai")


def start(user_id: uuid.UUID, kind: str, work, on_error=None) -> dict:
    """work(progress) returns the result (ids and codes, never answer keys). One open job per user."""
    with _lock:
        if any(j.user_id == user_id and j.state in ("QUEUED", "RUNNING") for j in _jobs.values()):
            raise Busy("Your previous request is still running. Please wait for it to finish.")
        job = Job(user_id, kind)
        _jobs[job.job_id] = job
        while len(_jobs) > KEEP and next(iter(_jobs.values())).state in ("DONE", "FAILED"):
            _jobs.popitem(last=False)
        view = job.view()
    _worker.submit(_run, job, work, on_error)
    return view


def _run(job: Job, work, on_error) -> None:
    def progress(message) -> None:
        job.progress = str(message)

    job.state = "RUNNING"
    try:
        with job_scope(job.user_id, job.kind in ("TUTOR", "PRACTICE_QUIZ")):
            job.result = work(progress)
        job.state = "DONE"
        return
    except (ai.AIError, DispatchBlocked) as error:
        reason = str(error)
    except ai.QuotaExceeded as error:
        reason = ai.friendly(f"daily limit: {error}")
    except Exception as error:
        # the type only: the message could contain a student's question
        logger.error("Education job %s failed: %s", job.kind, type(error).__name__)
        reason = "Something went wrong. Please try again."
    try:
        if on_error:
            on_error(reason)
    finally:
        job.error, job.state = reason, "FAILED"


def get(job_id: uuid.UUID, user_id: uuid.UUID) -> Job | None:
    """Only the user who started a job can see it."""
    job = _jobs.get(job_id)
    return job if job and job.user_id == user_id else None
