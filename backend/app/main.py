"""Starts the backend. Run with:  uvicorn app.main:app --reload"""
import asyncio
import contextlib
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.core.router import campus_router as campus_auth_router
from app.core.router import safety_router as safety_auth_router
from app.core.router import shared_router as shared_auth_router
from app.database import SessionLocal
from app.education.ai import check_ai_writer as ai_writer_check
from app.education import lectures as education
from app.education.course_routes import professor_courses_router, shared_router as education_shared_router, student_courses_router
from app.education.router import jobs_router, professor_router, student_router
from app.education.router import register_error_handlers as register_education_errors
from app.safety import live
from app.safety import service as safety_service
from app.safety import clips, uploads
from app.safety.dev_page import dev_router
from app.safety.live_camera import camera_router
from app.safety.router import (campus_router as campus_alerts_router, internal_router,
                               register_error_handlers, safety_router)
from app.wellbeing import activities, chats
from app.wellbeing.bloom import fixed_texts
from app.wellbeing.router import register_error_handlers as register_wellbeing_errors
from app.wellbeing.router import student_router as wellbeing_student_router
from app.wellbeing.router import therapist_router

logger = logging.getLogger(__name__)
VIDEO_CLEANUP_EVERY_SECONDS = 3600


def delete_old_videos() -> None:
    with SessionLocal() as db:
        uploads.delete_old_videos(db)
        clips.delete_old_clips(db)


def reset_interrupted_lectures() -> None:
    with SessionLocal() as db:
        education.reset_interrupted(db)


def copy_wellbeing_texts() -> None:
    try:
        with SessionLocal() as db:
            fixed_texts.copy_to_database(db)
            activities.copy_to_database(db)  # Joud's activities (update part C), next to the fixed ones
    except Exception as error:  # the app still starts, and the help replies do not need the copy
        logger.error("The well-being texts could not be copied to the database: %s", type(error).__name__)


async def background_jobs() -> None:
    """Every few seconds: escalate incidents nobody reviewed in time, and retry
    campus alerts that connected users have not received yet, and forget unsaved
    chats nobody uses. Every hour: delete uploaded videos older than the retention
    period."""
    last_cleanup = 0.0
    while True:
        await asyncio.sleep(settings.background_interval_seconds)
        try:
            for incident in await run_in_threadpool(safety_service.escalate_overdue):
                await live.to_security("INCIDENT_ESCALATED", incident)
            await live.push_pending()
            chats.forget_old()
            if time.monotonic() - last_cleanup > VIDEO_CLEANUP_EVERY_SECONDS:
                last_cleanup = time.monotonic()
                await run_in_threadpool(delete_old_videos)
        except Exception:
            logger.exception("Background job failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ai_writer_check()  # EDUCATION_WRITER=luna without OPENAI_API_KEY: stop here with a clear message
    live.set_loop(asyncio.get_running_loop())
    await run_in_threadpool(copy_wellbeing_texts)
    if settings.background_jobs:
        await run_in_threadpool(reset_interrupted_lectures)
    task = asyncio.create_task(background_jobs()) if settings.background_jobs else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    live.set_loop(None)


app = FastAPI(title="AI Smart & Safe Campus API", version="0.5.0", lifespan=lifespan)

app.include_router(shared_auth_router)
app.include_router(campus_auth_router)
app.include_router(safety_auth_router)
app.include_router(internal_router)
app.include_router(safety_router)
app.include_router(campus_alerts_router)
app.include_router(live.ws_router)
app.include_router(camera_router)
app.include_router(dev_router)
app.include_router(professor_router)
app.include_router(student_router)
app.include_router(professor_courses_router)
app.include_router(student_courses_router)
app.include_router(education_shared_router)
app.include_router(jobs_router)
app.include_router(wellbeing_student_router)
app.include_router(therapist_router)
register_error_handlers(app)
register_education_errors(app)
register_wellbeing_errors(app)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
