"""Evidence images: saved in a private folder, served only to signed-in Security staff."""
import base64
import binascii
import uuid
from pathlib import Path

from app.config import settings

_KINDS = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}


class BadEvidence(ValueError):
    pass


def decode(image_base64: str) -> tuple[bytes, str]:
    """Checks the image (JPEG or PNG, size limit) and returns (bytes, file extension)."""
    try:
        data = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError):
        raise BadEvidence("Evidence image is not valid base64")
    if len(data) > settings.evidence_max_bytes:
        raise BadEvidence("Evidence image is too large")
    for magic, extension in _KINDS.items():
        if data.startswith(magic):
            return data, extension
    raise BadEvidence("Evidence image must be JPEG or PNG")


def save(incident_id: uuid.UUID, data: bytes, extension: str) -> str:
    """Saves the image and returns its path relative to the evidence folder."""
    relative = Path(str(incident_id)) / f"{uuid.uuid4().hex}{extension}"
    target = Path(settings.evidence_dir) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return relative.as_posix()


def path_of(evidence_uri: str) -> Path | None:
    """Full path of a stored image, refusing anything outside the evidence folder."""
    base = Path(settings.evidence_dir).resolve()
    target = (base / evidence_uri).resolve()
    if base not in target.parents or not target.is_file():
        return None
    return target
