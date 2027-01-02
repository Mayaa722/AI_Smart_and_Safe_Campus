"""HTTP routes of the Safety module.

/internal/...               Safety AI service (service key, no user): detections, uploaded videos
/safety/...                 Website 2: Security (incidents) and Clinic (medical requests)
/campus/alerts...           Website 1: students and professors receive campus alerts
"""
import secrets
import uuid
from pathlib import Path

from fastapi import (APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request,
                     UploadFile, status)
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.dependencies import AuthContext, require
from app.core.models import Role, Website
from app.core.service import SessionInvalid, check_watch_ticket, watch_ticket
from app.database import get_db
from app.safety import clips, deliveries, evidence, service, uploads
from app.safety.detections import DetectionIn, SourceNotFound, handle_detection, summary
from app.safety.models import (ActionType, Alert, AlertDelivery, Camera, Incident, IncidentClip, IncidentStatus,
                               MedicalRequest, MedicalStatus, OPEN_STATUSES, Severity, VideoUpload)
from app.safety.states import InvalidTransition

security_only = require(Website.SAFETY, Role.SECURITY)
clinic_only = require(Website.SAFETY, Role.CLINIC)
security_or_clinic = require(Website.SAFETY, Role.SECURITY, Role.CLINIC)
campus_recipient = require(Website.CAMPUS, Role.STUDENT, Role.PROFESSOR)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(InvalidTransition)
    async def invalid_transition(_: Request, error: InvalidTransition):
        return JSONResponse({"detail": str(error)}, status_code=status.HTTP_409_CONFLICT)

    @app.exception_handler(service.NotAllowedNow)
    async def not_allowed_now(_: Request, error: service.NotAllowedNow):
        return JSONResponse({"detail": str(error)}, status_code=status.HTTP_409_CONFLICT)

    @app.exception_handler(service.ActionRefused)
    async def refused(_: Request, error: service.ActionRefused):
        return JSONResponse({"detail": str(error)}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(uploads.UploadRefused)
    async def upload_refused(_: Request, error: uploads.UploadRefused):
        return JSONResponse({"detail": str(error)}, status_code=error.status_code)

    @app.exception_handler(evidence.BadEvidence)
    async def bad_evidence(_: Request, error: evidence.BadEvidence):
        return JSONResponse({"detail": str(error)}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


# ---------- Safety AI service ----------

internal_router = APIRouter(prefix="/internal", tags=["safety: AI service"])


def service_key(x_service_key: str = Header(default="")) -> None:
    expected = settings.safety_service_key
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "SAFETY_SERVICE_KEY is not set")
    if not secrets.compare_digest(x_service_key, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid service key")


@internal_router.post("/detections", dependencies=[Depends(service_key)])
def report_detection(body: DetectionIn, db: Session = Depends(get_db)):
    try:
        return handle_detection(db, body)
    except SourceNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown camera or upload")


def _upload(db: Session, upload_id: uuid.UUID, lock: bool = False) -> VideoUpload:
    upload = db.get(VideoUpload, upload_id, with_for_update=lock)
    if upload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Upload not found")
    return upload


def _video_file(path: Path | None) -> FileResponse:
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This video is no longer stored")
    return FileResponse(path, headers={"Cache-Control": "no-store"})


@internal_router.get("/uploads/{upload_id}/video", dependencies=[Depends(service_key)])
def download_video_for_service(upload_id: uuid.UUID, db: Session = Depends(get_db)):
    return _video_file(uploads.path_of(_upload(db, upload_id)))


@internal_router.post("/uploads/{upload_id}/boxes", status_code=status.HTTP_204_NO_CONTENT,
                      dependencies=[Depends(service_key)])
def report_boxes(upload_id: uuid.UUID, body: uploads.BoxesIn, db: Session = Depends(get_db)):
    uploads.add_boxes(_upload(db, upload_id), body)


@internal_router.put("/uploads/{upload_id}/playable", status_code=status.HTTP_204_NO_CONTENT,
                     dependencies=[Depends(service_key)])
async def save_playable_copy(upload_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    """A WebM copy of a video that browsers cannot play. The body is the file."""
    await uploads.save_playable_copy(_upload(db, upload_id), request.stream())


@internal_router.post("/uploads/{upload_id}/status", dependencies=[Depends(service_key)])
def report_upload_status(upload_id: uuid.UUID, body: uploads.StatusIn, db: Session = Depends(get_db)):
    return uploads.summary(uploads.update_status(db, _upload(db, upload_id, lock=True), body))


# ---------- Website 2 ----------

safety_router = APIRouter(prefix="/safety", tags=["safety: Website 2"])


class SeverityIn(BaseModel):
    severity: Severity


class DismissIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class ConfirmIn(BaseModel):
    action_type: ActionType
    instructions: str = Field(min_length=1, max_length=2000)
    severity: Severity | None = None


class AlertIn(BaseModel):
    action_type: ActionType
    instructions: str = Field(min_length=1, max_length=2000)


class MedicalRequestIn(BaseModel):
    location: str | None = Field(default=None, max_length=200)


class CloseIn(BaseModel):
    final_outcome: str = Field(min_length=1, max_length=4000)


class MedicalStatusIn(BaseModel):
    status: MedicalStatus
    clinical_outcome: str | None = Field(default=None, max_length=4000)


def _incident(db: Session, incident_id: uuid.UUID) -> Incident:
    incident = db.get(Incident, incident_id, with_for_update=True)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
    return incident


@safety_router.get("/cameras")
def list_cameras(auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    return [{"camera_id": c.camera_id, "location": c.location, "status": c.status}
            for c in db.scalars(select(Camera).order_by(Camera.location))]


@safety_router.post("/uploads", status_code=status.HTTP_201_CREATED)
def upload_video(request: Request, file: UploadFile = File(...),
                 location: str = Form(min_length=1, max_length=200),
                 auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    """Security uploads a recorded video and says where it was filmed. Processing starts at once."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > (settings.upload_max_mb + 1) * 1024 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"The video is larger than {settings.upload_max_mb} MB")
    upload = uploads.save_upload(db, auth.user.user_id, file, location.strip())
    return uploads.summary(uploads.start_processing(db, upload))


@safety_router.get("/uploads")
def list_uploads(auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    return [uploads.summary(u) for u in db.scalars(select(VideoUpload).order_by(VideoUpload.uploaded_at.desc()))]


@safety_router.get("/uploads/{upload_id}")
def get_upload(upload_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    upload = _upload(db, upload_id)
    incidents = db.scalars(select(Incident).where(Incident.upload_id == upload_id)
                           .order_by(Incident.detected_at))
    return {**uploads.summary(upload), "incidents": [summary(i) for i in incidents]}


@safety_router.get("/uploads/{upload_id}/video")
def watch_video(upload_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    """The uploaded video, for Security only (supports seeking to video_offset_seconds)."""
    return _video_file(uploads.playable_path_of(_upload(db, upload_id)))


@safety_router.get("/uploads/{upload_id}/ticket")
def get_watch_ticket(upload_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    """The player asks for this first, then plays /stream?ticket=... in parts."""
    return {"ticket": watch_ticket(auth.session, str(_upload(db, upload_id).upload_id))}


@safety_router.get("/uploads/{upload_id}/stream")
def stream_video(upload_id: uuid.UUID, ticket: str = "", db: Session = Depends(get_db)):
    """The same as /video, for a <video> element: it needs a ticket instead of the token."""
    try:
        session = check_watch_ticket(db, ticket, str(upload_id))
    except SessionInvalid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This ticket is not valid any more")
    if session.website != Website.SAFETY.value or session.role != Role.SECURITY.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this")
    return _video_file(uploads.playable_path_of(_upload(db, upload_id)))


@safety_router.get("/uploads/{upload_id}/boxes")
def get_boxes(upload_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    """What the models saw so far, to draw on the playing video."""
    return uploads.boxes_of(_upload(db, upload_id))


@safety_router.post("/uploads/{upload_id}/process")
def process_again(upload_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    """Retry after processing failed (for example, the Safety AI service was not running)."""
    return uploads.summary(uploads.retry(db, _upload(db, upload_id, lock=True), auth.user.user_id))


@safety_router.get("/incidents")
def list_incidents(open_only: bool = True, status_filter: IncidentStatus | None = Query(default=None, alias="status"),
                   auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    query = select(Incident).order_by(Incident.priority.desc(), Incident.detected_at.desc())
    if status_filter:
        query = query.where(Incident.status == status_filter.value)
    elif open_only:
        query = query.where(Incident.status.in_([s.value for s in OPEN_STATUSES]))
    return [summary(i) for i in db.scalars(query)]


@safety_router.get("/incidents/{incident_id}")
def get_incident(incident_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
    return {**summary(incident), "dismissal_reason": incident.dismissal_reason,
            "final_outcome": incident.final_outcome,
            "medical_request": service.medical_summary(incident.medical_request) if incident.medical_request else None,
            "alerts": [{"alert_id": a.alert_id, "action_type": a.action_type, "instructions": a.instructions,
                        "sent_at": a.sent_at, "replaced_by_alert_id": a.replaced_by_alert_id}
                       for a in sorted(incident.alerts, key=lambda a: a.sent_at, reverse=True)]}


@safety_router.get("/incidents/{incident_id}/evidence")
def get_evidence(incident_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    incident = db.get(Incident, incident_id)
    path = evidence.path_of(incident.evidence_uri) if incident and incident.evidence_uri else None
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No evidence image")
    return FileResponse(path, headers={"Cache-Control": "no-store"})


@safety_router.get("/clips/{clip_id}")
def get_clip(clip_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    """The recorded moment of a live danger. The website plays its pictures, see clips.py."""
    path = clips.path_of(db.get(IncidentClip, clip_id))
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This recording is no longer stored")
    return FileResponse(path, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@safety_router.patch("/incidents/{incident_id}/severity")
def change_severity(incident_id: uuid.UUID, body: SeverityIn, auth: AuthContext = Depends(security_only),
                    db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    service.set_severity(db, incident, body.severity, auth.user.user_id)
    return summary(incident)


@safety_router.post("/incidents/{incident_id}/footage-review")
def start_footage_review(incident_id: uuid.UUID, auth: AuthContext = Depends(security_only),
                         db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    service.footage_review(db, incident, auth.user.user_id, start=True)
    return summary(incident)


@safety_router.post("/incidents/{incident_id}/footage-reviewed")
def finish_footage_review(incident_id: uuid.UUID, auth: AuthContext = Depends(security_only),
                          db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    service.footage_review(db, incident, auth.user.user_id, start=False)
    return summary(incident)


@safety_router.post("/incidents/{incident_id}/dismiss")
def dismiss_incident(incident_id: uuid.UUID, body: DismissIn, auth: AuthContext = Depends(security_only),
                     db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    service.dismiss(db, incident, auth.user.user_id, body.reason)
    return summary(incident)


@safety_router.get("/incidents/{incident_id}/alert-draft")
def get_alert_draft(incident_id: uuid.UUID, action_type: ActionType | None = None,
                    auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
    return service.alert_draft(incident, action_type)


@safety_router.post("/incidents/{incident_id}/confirm")
def confirm_incident(incident_id: uuid.UUID, body: ConfirmIn, auth: AuthContext = Depends(security_only),
                     db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    alert = service.confirm(db, incident, auth.user.user_id, body.action_type, body.instructions, body.severity)
    return {**summary(incident), "alert_id": alert.alert_id}


@safety_router.post("/incidents/{incident_id}/alerts")
def send_updated_alert(incident_id: uuid.UUID, body: AlertIn, auth: AuthContext = Depends(security_only),
                       db: Session = Depends(get_db)):
    """An updated campus alert for a confirmed incident. The incident state does not change."""
    incident = _incident(db, incident_id)
    alert = service.send_updated_alert(db, incident, auth.user.user_id, body.action_type, body.instructions)
    return {"alert_id": alert.alert_id, "incident_status": incident.status}


@safety_router.post("/incidents/{incident_id}/medical-request")
def create_medical_request(incident_id: uuid.UUID, body: MedicalRequestIn, auth: AuthContext = Depends(security_only),
                           db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    request = service.request_medical(db, incident, auth.user.user_id, body.location)
    return service.medical_summary(request)


@safety_router.post("/incidents/{incident_id}/respond")
def respond_without_medical(incident_id: uuid.UUID, auth: AuthContext = Depends(security_only),
                            db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    service.start_response(db, incident, auth.user.user_id)
    return summary(incident)


@safety_router.post("/incidents/{incident_id}/close")
def close_incident(incident_id: uuid.UUID, body: CloseIn, auth: AuthContext = Depends(security_only),
                   db: Session = Depends(get_db)):
    incident = _incident(db, incident_id)
    service.close(db, incident, auth.user.user_id, body.final_outcome)
    return summary(incident)


@safety_router.get("/alerts/{alert_id}/deliveries")
def delivery_counts(alert_id: uuid.UUID, auth: AuthContext = Depends(security_only), db: Session = Depends(get_db)):
    if db.get(Alert, alert_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found")
    rows = db.execute(select(AlertDelivery.delivery_status, func.count()).where(
        AlertDelivery.alert_id == alert_id).group_by(AlertDelivery.delivery_status)).all()
    acknowledged = db.scalar(select(func.count()).where(
        AlertDelivery.alert_id == alert_id, AlertDelivery.acknowledged.is_(True)))
    counts = {"PENDING": 0, "DELIVERED": 0, "FAILED": 0, **{s: n for s, n in rows}}
    return {**counts, "acknowledged": acknowledged, "total": sum(n for _, n in rows)}


@safety_router.get("/medical-requests")
def list_medical_requests(auth: AuthContext = Depends(security_or_clinic), db: Session = Depends(get_db)):
    return [service.medical_summary(r) for r in
            db.scalars(select(MedicalRequest).order_by(MedicalRequest.created_at.desc()))]


@safety_router.get("/medical-requests/{request_id}")
def get_medical_request(request_id: uuid.UUID, auth: AuthContext = Depends(security_or_clinic),
                        db: Session = Depends(get_db)):
    request = db.get(MedicalRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Medical request not found")
    return service.medical_summary(request)


@safety_router.post("/medical-requests/{request_id}/status")
def update_medical_request(request_id: uuid.UUID, body: MedicalStatusIn, auth: AuthContext = Depends(clinic_only),
                           db: Session = Depends(get_db)):
    request = db.get(MedicalRequest, request_id, with_for_update=True)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Medical request not found")
    service.update_medical(db, request, auth.user.user_id, body.status, body.clinical_outcome)
    return service.medical_summary(request)


# ---------- Website 1 ----------

campus_router = APIRouter(prefix="/campus/alerts", tags=["safety: Website 1 alerts"])


@campus_router.get("")
def my_alerts(auth: AuthContext = Depends(campus_recipient), db: Session = Depends(get_db)):
    """Active campus alerts for me. Opening the site counts as delivery."""
    return deliveries.list_and_mark_seen(db, auth.user.user_id)


@campus_router.post("/{alert_id}/acknowledge", status_code=status.HTTP_204_NO_CONTENT)
def acknowledge_alert(alert_id: uuid.UUID, auth: AuthContext = Depends(campus_recipient),
                      db: Session = Depends(get_db)):
    if not service.acknowledge(db, alert_id, auth.user.user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found")
