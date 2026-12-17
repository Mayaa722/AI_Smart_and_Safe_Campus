"""Safety AI service: runs the fire/smoke model on uploaded videos.

Run (from the safety_service folder):  uvicorn main:app --host 127.0.0.1 --port 8100
It only talks to the backend; it never writes to the database.
"""
import logging
import secrets
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from config import settings
from jobs import Backend, Worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.safety_service_key:
        raise SystemExit("SAFETY_SERVICE_KEY is not set in .env")
    if getattr(app.state, "find", None) is None:  # tests give a fake model instead
        from fire_smoke import Detector
        detector = Detector(settings.model_dir, settings.model_name or None,
                            settings.model_preset or None, settings.ov_device)
        app.state.find = detector.find
        app.state.model_info = {"model": detector.sel["name"], "preset": detector.sel["preset"],
                                "device": detector.device,
                                "thresholds": {"fire": detector.sel["thr"][1], "smoke": detector.sel["thr"][0]}}
    backend = getattr(app.state, "backend", None) or Backend(settings.backend_url, settings.safety_service_key)
    app.state.worker = Worker(app.state.find, backend, settings.sample_fps)
    yield


app = FastAPI(title="Safety AI service", version="0.1.0", lifespan=lifespan)


def service_key(x_service_key: str = Header(default="")) -> None:
    if not settings.safety_service_key or not secrets.compare_digest(x_service_key, settings.safety_service_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid service key")


class JobIn(BaseModel):
    upload_id: uuid.UUID
    max_seconds: float = Field(gt=0)


@app.post("/jobs", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(service_key)])
def add_job(body: JobIn, request: Request):
    """The backend asks for an uploaded video to be processed. Work happens in the background."""
    request.app.state.worker.add(str(body.upload_id), body.max_seconds)
    return {"queued": True, "waiting": request.app.state.worker.waiting()}


@app.get("/health")
def health(request: Request):
    return {"status": "ok", **getattr(request.app.state, "model_info", {}),
            "sample_fps": settings.sample_fps, "waiting": request.app.state.worker.waiting()}
