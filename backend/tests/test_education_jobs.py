"""What a job tells the page while it runs: the real step, how much of it is done, and what it works on."""
import threading

import pytest

from app.education import ai, jobs, lectures
from tests.test_education import PROF, STUD, campus, fake_ai, published, ready, search  # noqa: F401

CURRENT = "/education/jobs/current"


@pytest.fixture
def seen(monkeypatch):
    """Every (step name, detail) that any job reported, in order."""
    found, real = [], jobs.Job.__setattr__

    def watch(job, name, value):
        real(job, name, value)
        if name == "detail" and job.started:  # set last in progress()
            found.append((job.steps[job.step], value))
    monkeypatch.setattr(jobs.Job, "__setattr__", watch)
    return found


def test_the_step_never_goes_back_and_counts_slides(published):  # noqa: F811
    views = []

    def work(progress):
        job = jobs.current(published.student.user.user_id)
        for call in (("one",), ("two", "Describing slide 9 (4/12)"), ("one",), ("unknown",), ("two", "no count")):
            progress(*call)
            views.append((job.step, job.part))
        return {}
    published.student.done(jobs.start(published.student.user.user_id, "TEST", work, steps=("one", "two")))
    assert views == [(0, 0), (1, 0.25), (1, 0.25), (1, 0.25), (1, 0)]


def test_the_open_job_is_shown_only_to_its_user(published):  # noqa: F811
    gate = threading.Event()
    job = jobs.start(published.student.user.user_id, "TEST", lambda progress: gate.wait(20) and {}, about="x")
    try:
        mine = published.student.get(CURRENT)["job"]
        assert (mine["job_id"], mine["about"]) == (job["job_id"], "x")
        assert published.other_student.get(CURRENT) == {"job": None}
    finally:
        gate.set()
    published.student.done(job)
    assert published.student.get(CURRENT) == {"job": None}


def test_a_summary_reports_writing_then_checking(ready, seen):  # noqa: F811
    job = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/content", {"content_type": "SUMMARY"}, 202)
    assert (job["about"], job["steps"]) == (str(ready.lecture_id), list(lectures.SUMMARY_STEPS))
    ready.professor.done(job)
    assert list(dict.fromkeys(step for step, _ in seen)) == [ai.WRITE, ai.CHECK]


def test_the_tutor_reports_its_steps(published, seen):  # noqa: F811
    session = published.student.post(f"{STUD}/lectures/{published.lecture_id}/tutor", {}, 201)["session_id"]
    published.student.done(published.student.post(f"{STUD}/tutor/{session}/messages", {"text": "What is TCP?"}, 202))
    assert seen and seen[-1][0] == ai.WRITE
