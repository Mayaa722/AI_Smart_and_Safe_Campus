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
from app.database import SessionLocal
from app.safety import live
from app.safety import service as safety_service
from app.safety import uploads
from app.safety.dev_page import dev_router
from app.safety.live_camera import camera_router
from app.safety.router import (campus_router as campus_alerts_router, internal_router,
                               register_error_handlers, safety_router)

logger = logging.getLogger(__name__)
VIDEO_CLEANUP_EVERY_SECONDS = 3600


def delete_old_videos() -> None:
    with SessionLocal() as db:
        uploads.delete_old_videos(db)


async def background_jobs() -> None:
    """Every few seconds: escalate incidents nobody reviewed in time, and retry
    campus alerts that connected users have not received yet. Every hour: delete
    uploaded videos older than the retention period."""
    last_cleanup = 0.0
    while True:
        await asyncio.sleep(settings.background_interval_seconds)
        try:
            for incident in await run_in_threadpool(safety_service.escalate_overdue):
                await live.to_security("INCIDENT_ESCALATED", incident)
            await live.push_pending()
            if time.monotonic() - last_cleanup > VIDEO_CLEANUP_EVERY_SECONDS:
                last_cleanup = time.monotonic()
                await run_in_threadpool(delete_old_videos)
        except Exception:
            logger.exception("Background job failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    live.set_loop(asyncio.get_running_loop())
    task = asyncio.create_task(background_jobs()) if settings.background_jobs else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    live.set_loop(None)


app = FastAPI(title="AI Smart & Safe Campus API", version="0.3.0", lifespan=lifespan)

app.include_router(campus_auth_router)
app.include_router(safety_auth_router)
app.include_router(internal_router)
app.include_router(safety_router)
app.include_router(campus_alerts_router)
app.include_router(live.ws_router)
app.include_router(camera_router)
app.include_router(dev_router)
register_error_handlers(app)
# Later steps add: education and wellbeing routers.


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
