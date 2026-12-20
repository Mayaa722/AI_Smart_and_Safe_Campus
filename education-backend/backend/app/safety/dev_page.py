"""DEV TEST PAGE for the live camera, not the real frontend. Off unless DEV_TEST_PAGE=true."""
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import HTMLResponse

from app.config import settings

dev_router = APIRouter(include_in_schema=False)
PAGE = Path(__file__).with_name("dev_live_camera.html")


@dev_router.get("/dev/live-camera")
def live_camera_test_page():
    if not settings.dev_test_page:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})
