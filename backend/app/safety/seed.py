"""Demo safety data: the browser webcam used for live detection."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.safety.models import Camera

DEMO_WEBCAM_LOCATION = "Demo webcam"


def seed_demo_camera(db: Session) -> str:
    """Safe to run twice."""
    if db.scalar(select(Camera).where(Camera.location == DEMO_WEBCAM_LOCATION)):
        return f"exists   CAMERA     {DEMO_WEBCAM_LOCATION}"
    db.add(Camera(location=DEMO_WEBCAM_LOCATION, status="ACTIVE"))
    db.commit()
    return f"created  CAMERA     {DEMO_WEBCAM_LOCATION}"
