"""Uploaded videos (step 2B).

Flow:
1. Security uploads a video and enters its location -> saved in a private folder, status UPLOADED.
2. The backend asks the Safety AI service to process it (the service only gets the upload id).
3. The service downloads the video from the backend, reports PROCESSING with progress,
   sends each detection to /internal/detections, and ends with DONE or FAILED.
   It also sends the boxes of every checked frame, and a WebM copy when browsers cannot play
   the video, so Security can watch the video with the boxes on it.
4. Videos are deleted after the retention period (setting), counted from when the last
   incident ended, or from when processing finished if there was no incident.
"""
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal

import httpx2
from fastapi import UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.service import audit, now
from app.safety import live
from app.safety.models import (FINAL_STATUSES, Incident, UploadStatus as U, VideoUpload)

logger = logging.getLogger(__name__)
CHUNK = 1024 * 1024


class UploadRefused(Exception):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


class StatusIn(BaseModel):
    """What the Safety AI service reports about a video it is processing."""
    status: U
    progress_percent: int = Field(default=0, ge=0, le=100)
    duration_seconds: float | None = Field(default=None, ge=0)
    failure_reason: str | None = Field(default=None, max_length=500)
    people_count: int | None = Field(default=None, ge=0)      # now, shown live only
    max_people_count: int | None = Field(default=None, ge=0)  # the most so far, stored

    @model_validator(mode="after")
    def reason_when_failed(self):
        if self.status == U.FAILED and not self.failure_reason:
            raise ValueError("failure_reason is required when status is FAILED")
        if self.status == U.UPLOADED:
            raise ValueError("The service cannot set status UPLOADED")
        return self


Part = Annotated[float, Field(ge=0, le=1)]  # of the width or height of the picture


class BoxIn(BaseModel):
    label: Literal["FIRE", "SMOKE", "PERSON"]
    confidence: Part | None = None
    x1: Part
    y1: Part
    x2: Part
    y2: Part
    group: bool = False


class FrameIn(BaseModel):
    t: float = Field(ge=0)
    boxes: list[BoxIn] = Field(max_length=600)


class WindowIn(BaseModel):
    """One violence window of about 2 seconds."""
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    score: Part
    people: int = Field(ge=0)
    alarm: Literal["VIOLENCE", "POSSIBLE_VIOLENCE"] | None = None
    off_by_fire: bool = False


class BoxesIn(BaseModel):
    """What the models saw in the next part of a video."""
    frames: list[FrameIn] = Field(default=[], max_length=5000)
    windows: list[WindowIn] = Field(default=[], max_length=2000)
    fire_from: float | None = Field(default=None, ge=0)
    limits: dict[Literal["fire", "smoke", "violence", "possible_violence"], Part] | None = None  # only shown


# Moves the service may report. Retrying (FAILED -> UPLOADED) is done by Security, not the service.
ALLOWED = {
    U.UPLOADED: {U.PROCESSING, U.FAILED},
    U.PROCESSING: {U.PROCESSING, U.DONE, U.FAILED},
    U.DONE: set(),
    U.FAILED: set(),
}


def summary(upload: VideoUpload) -> dict:
    return {
        "upload_id": str(upload.upload_id), "file_name": upload.file_name, "location": upload.location,
        "status": upload.status, "progress_percent": upload.progress_percent,
        "failure_reason": upload.failure_reason, "size_bytes": upload.size_bytes,
        "duration_seconds": upload.duration_seconds, "uploaded_at": upload.uploaded_at,
        "processed_at": upload.processed_at, "video_available": upload.video_deleted_at is None,
        "max_people_count": upload.max_people_count,
        "crowded": upload.max_people_count is not None and upload.max_people_count >= settings.crowd_threshold,
    }


def path_of(upload: VideoUpload) -> Path | None:
    """Full path of the stored video, refusing anything outside the upload folder."""
    if upload.video_deleted_at is not None:
        return None
    base = Path(settings.upload_dir).resolve()
    target = (base / upload.storage_uri).resolve()
    if base not in target.parents or not target.is_file():
        return None
    return target


def _boxes_file(upload: VideoUpload) -> Path:
    return Path(settings.upload_dir) / f"{upload.upload_id}.boxes.jsonl"


def _copy_file(upload: VideoUpload) -> Path:
    return Path(settings.upload_dir) / f"{upload.upload_id}.play.webm"


def _only_while_processing(upload: VideoUpload) -> None:
    if upload.status != U.PROCESSING.value:
        raise UploadRefused("This video is not being processed", 409)


def add_boxes(upload: VideoUpload, body: BoxesIn) -> None:
    """One line of the file per part. The boxes are deleted together with the video."""
    _only_while_processing(upload)
    with _boxes_file(upload).open("a", encoding="utf-8") as out:
        out.write(body.model_dump_json() + "\n")


def boxes_of(upload: VideoUpload) -> dict:
    """available is False for a video that was checked before boxes were kept."""
    file, frames, windows, fire_from, limits = _boxes_file(upload), [], [], None, None
    available = file.is_file()
    if available:
        for line in file.read_text(encoding="utf-8").splitlines():
            part = json.loads(line)
            frames += part["frames"]
            windows += part["windows"]
            fire_from = part["fire_from"] if fire_from is None else fire_from
            limits = part.get("limits") or limits  # files from before the limits were kept have none
    return {"available": available, "frames": frames, "windows": windows, "fire_from": fire_from,
            "crowd_threshold": settings.crowd_threshold, "limits": limits,
            # For a video browsers cannot play: the website waits for the copy while the check is going on.
            "copy_ready": _copy_file(upload).is_file(),
            "checking": upload.status in (U.UPLOADED.value, U.PROCESSING.value)}


async def save_playable_copy(upload: VideoUpload, chunks: AsyncIterator[bytes]) -> None:
    _only_while_processing(upload)
    target = _copy_file(upload)
    unfinished, size = target.with_suffix(".part"), 0
    try:
        with unfinished.open("wb") as out:
            async for chunk in chunks:
                size += len(chunk)
                if size > settings.upload_max_mb * 1024 * 1024:
                    raise UploadRefused(f"The copy is larger than {settings.upload_max_mb} MB", 413)
                out.write(chunk)
        unfinished.replace(target)
    finally:
        unfinished.unlink(missing_ok=True)


def playable_path_of(upload: VideoUpload) -> Path | None:
    """The video Security watches: the WebM copy if there is one, else the uploaded file."""
    original, copy = path_of(upload), _copy_file(upload)
    return copy if original is not None and copy.is_file() else original


def _delete_extras(upload: VideoUpload) -> None:
    _boxes_file(upload).unlink(missing_ok=True)
    _copy_file(upload).unlink(missing_ok=True)


def save_upload(db: Session, user_id: uuid.UUID, file: UploadFile, location: str) -> VideoUpload:
    original = Path(file.filename or "").name
    extension = Path(original).suffix.lower()
    if extension not in settings.upload_extensions:
        allowed = ", ".join(sorted(e.lstrip(".") for e in settings.upload_extensions))
        raise UploadRefused(f"Only these video formats are allowed: {allowed}")

    upload_id = uuid.uuid4()
    relative = f"{upload_id}{extension}"
    target = Path(settings.upload_dir) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    limit = settings.upload_max_mb * 1024 * 1024
    size = 0
    try:
        with target.open("wb") as out:
            while chunk := file.file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise UploadRefused(f"The video is larger than {settings.upload_max_mb} MB", 413)
                out.write(chunk)
        if size == 0:
            raise UploadRefused("The file is empty")
    except BaseException:
        target.unlink(missing_ok=True)
        raise

    upload = VideoUpload(upload_id=upload_id, uploaded_by=user_id, file_name=original[:255] or relative,
                         storage_uri=relative, location=location, status=U.UPLOADED.value, size_bytes=size)
    db.add(upload)
    audit(db, "VIDEO_UPLOADED", performed_by=user_id, entity_type="video_upload", entity_id=upload_id,
          details={"size_bytes": size, "format": extension.lstrip(".")})
    db.commit()
    return upload


def send_job(upload_id: uuid.UUID) -> None:
    """Asks the Safety AI service to process a video. Raises if the service does not accept it."""
    response = httpx2.post(
        f"{settings.safety_service_url.rstrip('/')}/jobs",
        json={"upload_id": str(upload_id), "max_seconds": settings.upload_max_minutes * 60},
        headers={"X-Service-Key": settings.safety_service_key}, timeout=10)
    response.raise_for_status()


def start_processing(db: Session, upload: VideoUpload) -> VideoUpload:
    """Hands the video to the Safety AI service. If the service cannot be reached the upload
    is marked FAILED with a clear reason, and Security can retry."""
    try:
        send_job(upload.upload_id)
    except Exception as error:
        logger.warning("Safety AI service did not accept upload %s: %s", upload.upload_id, type(error).__name__)
        upload.status = U.FAILED.value
        upload.failure_reason = "The Safety AI service is not available. Try again in a moment."
        audit(db, "VIDEO_PROCESSING_FAILED", entity_type="video_upload", entity_id=upload.upload_id,
              details={"reason": "service unavailable"})
        db.commit()
    return upload


def retry(db: Session, upload: VideoUpload, user_id: uuid.UUID) -> VideoUpload:
    if upload.status != U.FAILED.value:
        raise UploadRefused("Only a video whose processing failed can be processed again", 409)
    if path_of(upload) is None:
        raise UploadRefused("This video is no longer stored", 409)
    _delete_extras(upload)
    upload.status = U.UPLOADED.value
    upload.failure_reason = None
    upload.progress_percent = 0
    upload.max_people_count = None
    audit(db, "VIDEO_PROCESSING_RETRIED", performed_by=user_id, entity_type="video_upload",
          entity_id=upload.upload_id)
    db.commit()
    return start_processing(db, upload)


def update_status(db: Session, upload: VideoUpload, body: StatusIn) -> VideoUpload:
    current = U(upload.status)
    if body.status not in ALLOWED[current]:
        raise UploadRefused(f"Cannot change an upload from {current.value} to {body.status.value}", 409)
    if body.duration_seconds is not None:
        upload.duration_seconds = body.duration_seconds
    if body.max_people_count is not None:
        upload.max_people_count = max(upload.max_people_count or 0, body.max_people_count)
    if body.status == U.PROCESSING:
        upload.progress_percent = max(upload.progress_percent, min(body.progress_percent, 99))
        if current == U.UPLOADED:
            audit(db, "VIDEO_PROCESSING_STARTED", entity_type="video_upload", entity_id=upload.upload_id)
    elif body.status == U.DONE:
        upload.progress_percent = 100
        upload.processed_at = now()
        audit(db, "VIDEO_PROCESSED", entity_type="video_upload", entity_id=upload.upload_id)
    else:
        upload.failure_reason = body.failure_reason
        upload.processed_at = now()
        audit(db, "VIDEO_PROCESSING_FAILED", entity_type="video_upload", entity_id=upload.upload_id,
              details={"reason": body.failure_reason})
    upload.status = body.status.value
    db.commit()
    live.publish(live.to_security("UPLOAD_PROGRESS", {**summary(upload), "people_count": body.people_count}))
    return upload


def delete_old_videos(db: Session) -> list[uuid.UUID]:
    """Deletes stored videos older than the retention period. The upload row and its
    incidents stay; only the video file goes. Returns the upload ids."""
    cutoff = now() - timedelta(days=settings.upload_retention_days)
    finals = [s.value for s in FINAL_STATUSES]
    deleted = []
    candidates = db.scalars(select(VideoUpload).where(
        VideoUpload.video_deleted_at.is_(None),
        VideoUpload.status.in_([U.DONE.value, U.FAILED.value]),
        VideoUpload.processed_at < cutoff))
    for upload in candidates:
        still_open = db.scalar(select(func.count()).select_from(Incident).where(
            Incident.upload_id == upload.upload_id, Incident.status.not_in(finals)))
        last_end = db.scalar(select(func.max(func.coalesce(Incident.closed_at, Incident.last_seen_at)))
                             .where(Incident.upload_id == upload.upload_id))
        if still_open or (last_end is not None and last_end >= cutoff):
            continue
        path = path_of(upload)
        if path is not None:
            path.unlink(missing_ok=True)
        _delete_extras(upload)
        upload.video_deleted_at = now()
        audit(db, "VIDEO_DELETED", entity_type="video_upload", entity_id=upload.upload_id,
              details={"reason": "retention period ended"})
        deleted.append(upload.upload_id)
    db.commit()
    return deleted
