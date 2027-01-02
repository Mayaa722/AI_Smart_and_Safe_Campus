"""Safety AI service: fire, smoke and violence on uploaded videos and on live camera frames.

Run (from the safety_service folder):  uvicorn main:app --host 127.0.0.1 --port 8100
It only talks to the backend; it never writes to the database.
"""
import logging
import secrets
import threading
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from config import settings
from jobs import Backend, Worker
from live import LiveCamera
from live_violence import LiveViolence, SharedModel, Turn
from violence_rules import Rules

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
                                "thresholds": {"fire": detector.sel["thr"][1], "smoke": detector.sel["thr"][0]},
                                "violence_model": settings.violence_model,
                                "violence_threshold": settings.violence_alert_threshold}
        from violence import load_model
        app.state.violence = load_model(settings.violence_model, settings.violence_model_dir,
                                        alert=settings.violence_alert_threshold)
    backend = getattr(app.state, "backend", None) or Backend(settings.backend_url, settings.safety_service_key)
    # A video job and the live camera share one model: one frame at a time.
    model_lock, find = threading.Lock(), app.state.find

    def one_at_a_time(frame):
        with model_lock:
            return find(frame)

    app.state.live_find, app.state.live_backend = one_at_a_time, backend
    violence, rules = getattr(app.state, "violence", None), Rules.of(settings)
    shared = SharedModel(violence) if violence else None
    app.state.live_violence = Turn(shared, live=True) if shared else None
    app.state.worker = Worker(one_at_a_time, backend, settings.sample_fps,
                              Turn(shared, live=False) if shared else None, rules,
                              (getattr(app.state, "model_info", None) or {}).get("thresholds"))
    yield


app = FastAPI(title="Safety AI service", version="0.1.0", lifespan=lifespan)


def key_is_valid(key: str) -> bool:
    return bool(settings.safety_service_key) and secrets.compare_digest(key, settings.safety_service_key)


def service_key(x_service_key: str = Header(default="")) -> None:
    if not key_is_valid(x_service_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid service key")


class JobIn(BaseModel):
    upload_id: uuid.UUID
    max_seconds: float = Field(gt=0)


@app.post("/jobs", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(service_key)])
def add_job(body: JobIn, request: Request):
    """The backend asks for an uploaded video to be processed. Work happens in the background."""
    request.app.state.worker.add(str(body.upload_id), body.max_seconds)
    return {"queued": True, "waiting": request.app.state.worker.waiting()}


@app.websocket("/live/{camera_id}")
async def live_camera(ws: WebSocket, camera_id: uuid.UUID):
    """The backend sends one JPEG at a time and waits for its boxes."""
    if not key_is_valid(ws.headers.get("x-service-key", "")):
        await ws.close(status.WS_1008_POLICY_VIOLATION)  # refused before the connection opens
        return
    await ws.accept()
    model, send = ws.app.state.live_violence, ws.app.state.live_backend.detection
    violence = LiveViolence(str(camera_id), model, Rules.of(settings), send) if model else None
    camera = LiveCamera(str(camera_id), ws.app.state.live_find, send, violence=violence)
    try:
        while True:
            await ws.send_json(await run_in_threadpool(camera.check, await ws.receive_bytes()))
    except WebSocketDisconnect:
        pass
    finally:
        await run_in_threadpool(camera.close)


@app.get("/health")
def health(request: Request):
    return {"status": "ok", **getattr(request.app.state, "model_info", {}),
            "sample_fps": settings.sample_fps, "waiting": request.app.state.worker.waiting()}
