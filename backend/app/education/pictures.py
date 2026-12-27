"""Course pictures. Every course has one from the first day: a drawing chosen from its name (made in the website's
code, no AI), a drawing the professor chose, or the professor's own JPG or PNG.

Only a professor of the course can change it. The upload is checked: type (by its first bytes) and size.
"""
import hashlib
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.education import student
from app.education.lectures import Refused, my_course
from app.education.models import Course, CourseAssignment, CoursePicture

MAX_MB = 2
FORMATS = {".jpg": ("image/jpeg", b"\xff\xd8\xff"), ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
           ".png": ("image/png", b"\x89PNG\r\n\x1a\n")}


def folder() -> Path:
    return Path(settings.education_dir) / "pictures"


def _remove_upload(course: Course) -> None:
    if course.picture_uri:
        (folder() / course.picture_uri).unlink(missing_ok=True)
    course.picture_uri = course.picture_type = None


def choose_drawing(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, drawing: str | None) -> Course:
    """None goes back to the drawing chosen from the course name."""
    course = my_course(db, professor_id, course_id)
    if drawing == CoursePicture.UPLOAD.value:
        raise Refused("Upload a JPG or PNG file instead", 422)
    _remove_upload(course)
    course.picture = drawing
    db.commit()
    return course


def upload(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, file: UploadFile) -> Course:
    course = my_course(db, professor_id, course_id)
    extension = Path((file.filename or "").replace("\\", "/")).suffix.lower()
    if extension not in FORMATS:
        raise Refused("Upload a JPG or PNG picture", 422)
    media_type, start = FORMATS[extension]
    data = file.file.read(MAX_MB * 1024 * 1024 + 1)
    if len(data) > MAX_MB * 1024 * 1024:
        raise Refused(f"The picture is larger than {MAX_MB} MB", 413)
    if not data.startswith(start):
        raise Refused(f"This is not a real {extension[1:].upper()} picture", 422)
    folder().mkdir(parents=True, exist_ok=True)
    name = f"{course_id}_{hashlib.sha256(data).hexdigest()[:12]}{'.png' if media_type == 'image/png' else '.jpg'}"
    (folder() / name).write_bytes(data)
    if course.picture_uri and course.picture_uri != name:
        (folder() / course.picture_uri).unlink(missing_ok=True)
    course.picture, course.picture_uri, course.picture_type = CoursePicture.UPLOAD.value, name, media_type
    db.commit()
    return course


def open_picture(db: Session, user_id: uuid.UUID, role: str, course_id: uuid.UUID) -> tuple[bytes, str]:
    """For the professors of the course and its enrolled students."""
    course = db.get(Course, course_id)
    allowed = course is not None and (
        db.get(CourseAssignment, (course_id, user_id)) is not None if role == "PROFESSOR"
        else student.enrolled(db, user_id, course_id))
    if not allowed or not course.picture_uri:
        raise Refused("No picture", 404)
    path = folder() / course.picture_uri
    if not path.is_file():
        raise Refused("No picture", 404)
    return path.read_bytes(), course.picture_type
