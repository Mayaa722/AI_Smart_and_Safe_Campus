"""Recorded moments of live dangers: the seconds before and after a detection on a live camera.

1. While a camera runs, its newest pictures (10 seconds) are kept in memory only.
2. When a live incident opens, or its smoke becomes fire, they are saved at once, so Security can
   watch what happened from the first moment.
3. The pictures of the next 10 seconds are added, and the file is saved again. Nothing else is stored.

The JPEG pictures are saved as they came. Making a video file takes about 11 seconds of processor time
per clip, which the live detection needs. The Safety website plays them one after another.

File: MAGIC, the length of the header (4 bytes), the header (JSON: times, sizes and boxes), then the pictures.
"""
import json
import logging
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.service import audit, now
from app.database import SessionLocal
from app.safety import live
from app.safety.models import FINAL_STATUSES, Incident, IncidentClip

logger = logging.getLogger(__name__)
MAGIC = b"NXCLIP1\n"
KEEP_AFTER_STOP = 5  # seconds: the last detection can arrive just after the camera stopped

clock = time.monotonic
_lock = threading.Lock()  # pictures come from the event loop, detections from worker threads
_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clips")


class Recording:
    """One clip that is being made."""

    def __init__(self, incident_id: uuid.UUID, event_type: str, frames: list, moment: float):
        self.clip_id, self.incident_id, self.event_type = uuid.uuid4(), incident_id, event_type
        self.frames, self.moment = frames, moment
        self.writing, self.complete = threading.Lock(), False


class CameraMemory:
    """The newest pictures of one running camera: [seconds, JPEG, boxes or None when it was not checked]."""

    def __init__(self):
        self.frames: deque = deque()
        self.recordings: list[Recording] = []
        self.running = True

    def add(self, frame: bytes) -> None:
        current, done = clock(), []
        with _lock:
            # A browser that sends too fast must not fill the memory
            if self.frames and current - self.frames[-1][0] < 0.5 / settings.live_max_fps:
                return
            picture = [current, frame, None]
            self.frames.append(picture)
            while self.frames[0][0] < current - settings.clip_seconds_before:
                self.frames.popleft()
            for recording in list(self.recordings):
                if current - recording.moment <= settings.clip_seconds_after:
                    recording.frames.append(picture)
                else:
                    self.recordings.remove(recording)
                    done.append(recording)
        for recording in done:
            _writer.submit(_finish, recording)

    def saw(self, frame: bytes, answer: dict) -> None:
        """Keeps what the model saw on this picture, so the recording can show the same boxes as the live camera."""
        width, height = answer.get("width"), answer.get("height")
        if not width or not height:
            return
        boxes = [{"label": "FIRE" if "fire" in b["label"].lower() else "SMOKE", "confidence": b["confidence"],
                  "x1": round(b["x1"] / width, 4), "y1": round(b["y1"] / height, 4),
                  "x2": round(b["x2"] / width, 4), "y2": round(b["y2"] / height, 4)}
                 for b in answer.get("boxes", [])]
        boxes += [{"label": "PERSON", "confidence": None, "x1": round(p["x1"] / width, 4), "y1": round(p["y1"] / height, 4),
                   "x2": round(p["x2"] / width, 4), "y2": round(p["y2"] / height, 4), "group": p["group"]}
                  for p in answer.get("people", [])]  # only sent during violence
        with _lock:
            for picture in reversed(self.frames):
                if picture[1] is frame:
                    picture[2] = boxes
                    return

    def stop(self) -> None:
        """The camera stopped: what is being recorded ends here."""
        with _lock:
            self.running = False
            done, self.recordings = self.recordings, []
        for recording in done:
            _writer.submit(_finish, recording)


_cameras: dict[uuid.UUID, CameraMemory] = {}


def open_camera(camera_id: uuid.UUID) -> CameraMemory:
    memory = CameraMemory()
    with _lock:
        _cameras[camera_id] = memory
    return memory


def forget(camera_id: uuid.UUID, memory: CameraMemory) -> None:
    """Drops the pictures of a stopped camera, unless it was started again."""
    with _lock:
        if _cameras.get(camera_id) is memory:
            del _cameras[camera_id]


def start(camera_id: uuid.UUID | None, incident_id: uuid.UUID, event_type: str) -> None:
    """Saves the seconds before this moment and goes on recording. A problem here never stops an incident."""
    try:
        with _lock:
            memory = _cameras.get(camera_id)
            if memory is None or not memory.frames or settings.clip_seconds_before + settings.clip_seconds_after == 0:
                return
            recording = Recording(incident_id, event_type, list(memory.frames), clock())
            running = memory.running
            if running:
                memory.recordings.append(recording)
        _save(recording, complete=not running)
    except Exception:
        logger.exception("The recording of incident %s could not be started", incident_id)


def _finish(recording: Recording) -> None:
    try:
        _save(recording, complete=True)
        live.publish(live.to_security("INCIDENT_CLIP", {"incident_id": str(recording.incident_id)}))
    except Exception:
        logger.exception("The recording of incident %s could not be finished", recording.incident_id)


def _save(recording: Recording, complete: bool) -> None:
    with recording.writing:
        if recording.complete:
            return  # the camera stopped while the first part was still being saved
        with _lock:
            frames = list(recording.frames)
        first = frames[0][0]
        _write(_path(recording.clip_id), frames)
        with SessionLocal() as db:
            clip = db.get(IncidentClip, recording.clip_id)
            if clip is None:
                clip = IncidentClip(clip_id=recording.clip_id, incident_id=recording.incident_id,
                                    event_type=recording.event_type,
                                    moment_seconds=round(max(0.0, recording.moment - first), 2))
                db.add(clip)
            clip.seconds = round(frames[-1][0] - first, 2)
            clip.complete = recording.complete = complete
            try:
                db.commit()
            except Exception:
                # Without its row nobody would ever delete this file
                _path(recording.clip_id).unlink(missing_ok=True)
                raise


def _write(target: Path, frames: list) -> None:
    first = frames[0][0]
    header = json.dumps({"times": [round(t - first, 3) for t, _, _ in frames],
                         "sizes": [len(frame) for _, frame, _ in frames],
                         "boxes": [boxes for _, _, boxes in frames]}).encode()
    target.parent.mkdir(parents=True, exist_ok=True)
    unfinished = target.with_suffix(".part")
    try:
        with unfinished.open("wb") as out:
            out.write(MAGIC + len(header).to_bytes(4, "big") + header)
            out.writelines(frame for _, frame, _ in frames)
        unfinished.replace(target)
    finally:
        unfinished.unlink(missing_ok=True)


def _path(clip_id: uuid.UUID) -> Path:
    return Path(settings.upload_dir) / "clips" / f"{clip_id}.clip"


def path_of(clip: IncidentClip | None) -> Path | None:
    if clip is None or clip.deleted_at is not None:
        return None
    path = _path(clip.clip_id)
    return path if path.is_file() else None


def summary(clip: IncidentClip) -> dict:
    return {"clip_id": str(clip.clip_id), "event_type": clip.event_type, "seconds": clip.seconds,
            "moment_seconds": clip.moment_seconds, "complete": clip.complete}


def delete_old_clips(db: Session) -> list[uuid.UUID]:
    """Deletes recordings this long after their incident ended. The incident and the row stay."""
    cutoff = now() - timedelta(days=settings.clip_retention_days)
    old = db.scalars(select(IncidentClip).join(Incident).where(
        IncidentClip.deleted_at.is_(None), Incident.status.in_([s.value for s in FINAL_STATUSES]),
        func.coalesce(Incident.closed_at, Incident.last_seen_at) < cutoff)).all()
    for clip in old:
        _path(clip.clip_id).unlink(missing_ok=True)
        clip.deleted_at = now()
        audit(db, "CLIP_DELETED", entity_type="incident", entity_id=clip.incident_id,
              details={"reason": "retention period ended"})
    db.commit()
    return [clip.clip_id for clip in old]
