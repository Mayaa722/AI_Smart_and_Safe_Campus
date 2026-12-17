"""Starts the backend. Run with:  uvicorn app.main:app --reload"""
import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.core.router import campus_router as campus_auth_router
from app.core.router import safety_router as safety_auth_router
from app.safety import live
from app.safety import service as safety_service
from app.safety.router import (campus_router as campus_alerts_router, internal_router,
                               register_error_handlers, safety_router)

logger = logging.getLogger(__name__)


async def background_jobs() -> None:
    """Every few seconds: escalate incidents nobody reviewed in time, and retry
    campus alerts that connected users have not received yet."""
    while True:
        await asyncio.sleep(settings.background_interval_seconds)
        try:
            for incident in await run_in_threadpool(safety_service.escalate_overdue):
                await live.to_security("INCIDENT_ESCALATED", incident)
            await live.push_pending()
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


app = FastAPI(title="AI Smart & Safe Campus API", version="0.2.0", lifespan=lifespan)

app.include_router(campus_auth_router)
app.include_router(safety_auth_router)
app.include_router(internal_router)
app.include_router(safety_router)
app.include_router(campus_alerts_router)
app.include_router(live.ws_router)
register_error_handlers(app)
# Later steps add: education and wellbeing routers.


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
