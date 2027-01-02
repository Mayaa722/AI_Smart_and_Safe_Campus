"""Professor side: lectures, uploaded files, AI content and its review.

File:     UPLOADED -> PROCESSING -> READY or FAILED (can be processed again)
Content:  AI writes -> checked by another AI model -> VALIDATED -> APPROVED -> PUBLISHED
          REJECTED is possible at every step, also after publishing (takes it away from students).
Content that fails the checks is never saved: the professor sees why and can try again.
"""
import hashlib
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.service import audit, now
from app.database import SessionLocal
from app.education import ai, jobs, notifications
from app.education.models import (ContentStatus as C, ContentType, Course, CourseAssignment,
                                  GeneratedEducationalContent as Content, Lecture, LectureConcept, LectureMaterial,
                                  MaterialStatus as M)
from smartcampus.features.concepts import extract_concepts
from smartcampus.features.explain import ExplanationSession, answer
from smartcampus.features.summary import summarize

CHUNK = 1024 * 1024
# extension -> (media type, how such a file starts)
FORMATS = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", b"PK\x03\x04"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04"),
}
# Code-check findings a professor can judge alone; any other finding blocks the content.
ONLY_WARN = ("Summary too short", "Summary too long", "Answer too long")


class Refused(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


# ---------- access: 404 for anything outside the professor's own courses ----------

def my_courses(db: Session, professor_id: uuid.UUID) -> list[Course]:
    return list(db.scalars(select(Course).join(CourseAssignment).where(
        CourseAssignment.professor_id == professor_id).order_by(Course.code)))


def my_course(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID) -> Course:
    if db.get(CourseAssignment, (course_id, professor_id)) is None:
        raise Refused("Unknown course", 404)
    return db.get(Course, course_id)


def _mine(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID | None, what: str) -> Lecture:
    lecture = db.get(Lecture, lecture_id) if lecture_id else None
    # a student's own file has no course, so no professor can ever reach it
    if lecture is None or lecture.course_id is None \
            or db.get(CourseAssignment, (lecture.course_id, professor_id)) is None:
        raise Refused(f"Unknown {what}", 404)
    return lecture


def my_lecture(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID) -> Lecture:
    return _mine(db, professor_id, lecture_id, "lecture")


def my_material(db: Session, professor_id: uuid.UUID, material_id: uuid.UUID) -> LectureMaterial:
    material = db.get(LectureMaterial, material_id)
    _mine(db, professor_id, material.lecture_id if material else None, "file")
    return material


def my_content(db: Session, professor_id: uuid.UUID, content_id: uuid.UUID, lock: bool = False) -> Content:
    content = db.get(Content, content_id, with_for_update=lock)
    _mine(db, professor_id, content.lecture_id if content else None, "content")
    return content


# ---------- views ----------

def lecture_view(lecture: Lecture) -> dict:
    return {"lecture_id": str(lecture.lecture_id), "title": lecture.title, "sequence": lecture.sequence,
            "course_id": str(lecture.course_id) if lecture.course_id else None, "hidden": lecture.hidden_at is not None}


def material_view(m: LectureMaterial) -> dict:
    return {"material_id": str(m.material_id), "lecture_id": str(m.lecture_id), "file_name": m.file_name,
            "media_type": m.media_type, "size_bytes": m.size_bytes, "status": m.status,
            "failure_reason": m.failure_reason, "uploaded_at": m.uploaded_at}


def content_view(c: Content) -> dict:
    """For professors. Students get student.published_view()."""
    return {"content_id": str(c.content_id), "lecture_id": str(c.lecture_id), "material_id": str(c.material_id),
            "content_type": c.content_type, "version": c.version, "status": c.status,
            "title": c.body.get("title"), "text": ai.readable(c.body.get("text")), "slides": ai.slides_of(c.citations),
            "uncertainties": [ai.readable(u) for u in c.body.get("uncertainties", [])],
            "warnings": c.body.get("warnings", []), "created_at": c.created_at, "reviewed_at": c.reviewed_at,
            "published_at": c.published_at, "review_note": c.review_note, "writer": c.writer}


# ---------- lectures and files ----------

def next_number(db: Session, course_id: uuid.UUID) -> int:
    db.get(Course, course_id, with_for_update=True)  # two new lectures never get the same number
    return (db.scalar(select(func.max(Lecture.sequence)).where(Lecture.course_id == course_id)) or 0) + 1


def change_lecture(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID, title: str | None,
                   course_id: uuid.UUID | None) -> Lecture:
    """Renames the lecture or moves it, with its files and AI content, to another course of the same professor."""
    lecture = my_lecture(db, professor_id, lecture_id)
    if title:
        lecture.title = title
    if course_id and course_id != lecture.course_id:
        my_course(db, professor_id, course_id)
        audit(db, "LECTURE_MOVED", professor_id, "lecture", lecture_id,
              {"from": str(lecture.course_id), "to": str(course_id)})
        lecture.sequence, lecture.course_id = next_number(db, course_id), course_id
    db.commit()
    return lecture


def hide_lecture(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID, hidden: bool) -> Lecture:
    lecture = my_lecture(db, professor_id, lecture_id)
    if hidden != (lecture.hidden_at is not None):
        lecture.hidden_at = now() if hidden else None
        audit(db, "LECTURE_HIDDEN" if hidden else "LECTURE_RESTORED", professor_id, "lecture", lecture_id)
        db.commit()
    return lecture


def add_lecture(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, title: str) -> Lecture:
    my_course(db, professor_id, course_id)
    lecture = Lecture(lecture_id=uuid.uuid4(), course_id=course_id, title=title,
                      sequence=next_number(db, course_id))
    db.add(lecture)
    audit(db, "LECTURE_CREATED", professor_id, "lecture", lecture.lecture_id)
    db.commit()
    return lecture


def file_path(material: LectureMaterial) -> Path:
    return Path(settings.education_dir) / "files" / material.storage_uri


def doc_id(material: LectureMaterial) -> str:
    """The processed copy is found by the file's fingerprint, which is part of its stored name."""
    return Path(material.storage_uri).stem.split("_")[1]


def save_file(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID, file: UploadFile) -> LectureMaterial:
    my_lecture(db, professor_id, lecture_id)
    material = store(file, lecture_id, professor_id)
    db.add(material)
    audit(db, "MATERIAL_UPLOADED", professor_id, "lecture_material", material.material_id,
          {"size_bytes": material.size_bytes})
    db.commit()
    return material


def store(file: UploadFile, lecture_id: uuid.UUID | None, uploaded_by: uuid.UUID | None,
          formats: dict = FORMATS, folder_name: str = "files", max_mb: int | None = None) -> LectureMaterial:
    """Checks the file and saves it on disk. The caller adds the returned row and commits."""
    original = Path((file.filename or "").replace("\\", "/")).name
    extension = Path(original).suffix.lower()
    if extension not in formats:
        names = [e[1:].upper() for e in formats]
        raise Refused(f"Upload a {', '.join(names[:-1])} or {names[-1]} file", 422)
    media_type, start = formats[extension]
    max_mb = max_mb or settings.lecture_max_mb
    material_id, limit, size, digest = uuid.uuid4(), max_mb * CHUNK, 0, hashlib.sha256()
    folder = Path(settings.education_dir) / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{material_id}.part"
    try:
        with partial.open("wb") as out:
            while chunk := file.file.read(CHUNK):
                if size == 0 and not chunk.startswith(start):
                    raise Refused(f"This is not a real {extension[1:].upper()} file", 422)
                size += len(chunk)
                if size > limit:
                    raise Refused(f"The file is larger than {max_mb} MB", 413)
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise Refused("The file is empty", 422)
        stored = f"{material_id}_{digest.hexdigest()[:12]}{extension}"
        partial.replace(folder / stored)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return LectureMaterial(material_id=material_id, lecture_id=lecture_id, uploaded_by=uploaded_by,
                           file_name=original[-255:], media_type=media_type, size_bytes=size, storage_uri=stored,
                           status=M.UPLOADED.value)


PROCESS_STEPS = ("Reading the file", "Describing the slides", "Building the search index", "Finding the main concepts")


def process(user_id: uuid.UUID, material: LectureMaterial) -> dict:
    """Starts (or repeats) processing. Finished AI work is cached, so repeating only does what is missing."""
    if material.status == M.PROCESSING.value:
        raise Refused("This file is already being processed")
    material_id = material.material_id

    def failed(reason: str) -> None:
        with SessionLocal() as db:
            m = db.get(LectureMaterial, material_id)
            m.status, m.failure_reason = M.FAILED.value, reason
            audit(db, "MATERIAL_FAILED", entity_type="lecture_material", entity_id=material_id)
            if m.uploaded_by is not None:  # a professor's lecture file, not a student's own file
                notifications.add(db, [m.uploaded_by], "FILE_FAILED", f"{m.file_name} could not be opened",
                                  {"lecture_id": str(m.lecture_id), "material_id": str(material_id)})
            db.commit()

    return jobs.start(user_id, "PROCESS_MATERIAL", lambda progress: _process(material_id, progress), failed,
                      about=material_id, steps=PROCESS_STEPS)


def _process(material_id: uuid.UUID, progress) -> dict:
    with SessionLocal() as db:
        material = db.get(LectureMaterial, material_id)
        material.status, material.failure_reason = M.PROCESSING.value, None
        db.commit()
        progress(PROCESS_STEPS[0])
        lecture = ai.read_file(file_path(material), material.file_name)
        progress(PROCESS_STEPS[1])
        lecture.describe(lambda detail: progress(PROCESS_STEPS[1], detail))
        progress(PROCESS_STEPS[2])
        lecture.retriever.index()
        progress(PROCESS_STEPS[3])
        warnings = list(lecture.document.get("warnings", []))
        error = _add_concepts(db, material, lecture)
        if error:  # the lecture works without concepts; processing again retries only this
            warnings.append(f"The concepts could not be extracted. {error} Process the file again later.")
        material.status = M.READY.value
        audit(db, "MATERIAL_READY", entity_type="lecture_material", entity_id=material_id)
        db.commit()
        return {"material_id": str(material_id), "slides": lecture.document["page_count"], "warnings": warnings}


def _add_concepts(db: Session, material: LectureMaterial, lecture) -> str | None:
    """One AI call per file, saved so it never repeats. Returns a message when it did not work."""
    existing = list(db.scalars(select(LectureConcept).where(LectureConcept.lecture_id == material.lecture_id)))
    if any(c.startswith(lecture.doc_id) for concept in existing for c in concept.citations):
        return None
    try:
        concepts, error = extract_concepts(lecture)
    except ai.QuotaExceeded as limit:
        return ai.friendly(f"daily limit: {limit}")
    by_name = {c.name.casefold(): c for c in existing}
    for c in concepts:
        same = by_name.get(c["name"].casefold())
        if same:  # the new file teaches a known concept: add its slides
            same.citations = [*same.citations, *c["slide_ids"]]
        else:
            concept = LectureConcept(lecture_id=material.lecture_id, name=c["name"], definition=c["definition"],
                                     citations=c["slide_ids"])
            by_name[c["name"].casefold()] = concept
            db.add(concept)
    return ai.friendly(error) if error else None


def reset_interrupted(db: Session) -> None:
    """At startup: nothing can still be processing after a restart."""
    for material in db.scalars(select(LectureMaterial).where(LectureMaterial.status == M.PROCESSING.value)):
        material.status = M.FAILED.value
        material.failure_reason = "The server was restarted during processing. Process the file again."
    db.commit()


# ---------- AI content ----------

SUMMARY_STEPS = (ai.WRITE, ai.CHECK)
EXPLAIN_STEPS = (ai.FIND, ai.WRITE, ai.CHECK)


def newest_ready(db: Session, lecture_id: uuid.UUID) -> LectureMaterial | None:
    return db.scalar(select(LectureMaterial).where(
        LectureMaterial.lecture_id == lecture_id, LectureMaterial.status == M.READY.value)
        .order_by(LectureMaterial.uploaded_at.desc()).limit(1))


def generate(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID, content_type: ContentType,
             topic: str | None, note: str | None = None, writer: str | None = None) -> dict:
    my_lecture(db, professor_id, lecture_id)
    material = newest_ready(db, lecture_id)
    if material is None:
        raise Refused("Upload a lecture file first and wait until it is READY")
    material_id = material.material_id
    return jobs.start(professor_id, f"GENERATE_{content_type.value}",
                      lambda progress: write_content(professor_id, material_id, content_type, topic, progress, note),
                      about=lecture_id, steps=SUMMARY_STEPS if content_type == ContentType.SUMMARY else EXPLAIN_STEPS,
                      writer=writer)


def _write(lecture, content_type: ContentType, topic: str | None,
           note: str | None = None) -> tuple[dict, dict | None, dict | None, str | None]:
    """Runs the AI. Returns (full record, raw output, body to save, provider error)."""
    if content_type == ContentType.SUMMARY:
        record = summarize(lecture, verify=True)
        output = record["output"]
        body = output and {"title": output["title"], "text": output["body"], "uncertainties": output["uncertainties"]}
        return record, output, body, record["generation"]["error"]
    # the summary writer takes no instructions; an explanation can carry what the professor asked to change
    request = f"Explain this topic from the lecture: {topic}" + (f"\nThe professor asked: {note}" if note else "")
    record = answer(lecture, ExplanationSession(), request, "direct", verify=True)
    if record["status"] in ("not_covered", "not_covered_gate"):
        raise ai.AIError("The lecture slides do not cover this topic.")
    output = record["output"]
    return record, output, output and {"title": topic, "text": output["answer"], "uncertainties": []}, record["error"]


def write_content(professor_id: uuid.UUID | None, material_id, content_type: ContentType, topic: str | None,
                  progress, note: str | None = None) -> dict:
    """professor_id is None for a student's own file: the audit log never names a student for studying."""
    with SessionLocal() as db:
        material = db.get(LectureMaterial, material_id)
        lecture = ai.open_lecture(doc_id(material), material.file_name)
        lecture.on_step = progress
        record, output, body, error = _write(lecture, content_type, topic, note)
        if output is None:
            raise ai.AIError(ai.friendly(error))
        # luna has no AI fact checker (Maya): there the Python checks decide ("code_checked")
        if record["status"] not in ("verified", "code_checked"):
            if record.get("check_error"):
                raise ai.AIError("The text could not be checked, so it was not saved. "
                                 + ai.friendly(record["check_error"]))
            raise ai.AIError("The text did not pass the fact check against the slides, so it was not saved. "
                             "Please try again.")
        issues = [f["issue"] for f in record.get("code_findings") or []]
        blocking = [i for i in issues if i not in ONLY_WARN]
        if blocking:
            raise ai.AIError("The text was not saved: " + "; ".join(blocking))
        body["warnings"] = issues
        version = (db.scalar(select(func.max(Content.version)).where(
            Content.lecture_id == material.lecture_id, Content.content_type == content_type.value)) or 0) + 1
        content = Content(content_id=uuid.uuid4(), lecture_id=material.lecture_id, material_id=material_id,
                          content_type=content_type.value, version=version, body=body,
                          citations=ai.cited(body["text"], output["citations"]), status=C.VALIDATED.value,
                          review_note=note, **ai.made_by(lecture))
        db.add(content)
        audit(db, "CONTENT_GENERATED", professor_id, "generated_educational_content", content.content_id,
              {"content_type": content_type.value, "version": version})
        if professor_id is not None:
            lecture_row = db.get(Lecture, material.lecture_id)
            what = "summary" if content_type == ContentType.SUMMARY else "explanation"
            notifications.add(db, [professor_id], "DRAFT_READY", f"The {what} of {lecture_row.title} is ready to review",
                              {"content_id": str(content.content_id), "lecture_id": str(lecture_row.lecture_id)})
        db.commit()
        return {"content_id": str(content.content_id)}


# action -> (allowed current statuses, new status)
REVIEW = {
    "approve": ({C.VALIDATED}, C.APPROVED),
    "publish": ({C.APPROVED}, C.PUBLISHED),
    "reject": ({C.VALIDATED, C.APPROVED, C.PUBLISHED}, C.REJECTED),
}


def review(db: Session, professor_id: uuid.UUID, content_id: uuid.UUID, action: str,
           note: str | None = None) -> Content:
    # locked, so two clicks at the same moment cannot both change the status
    content = my_content(db, professor_id, content_id, lock=True)
    allowed, new = REVIEW[action]
    if C(content.status) not in allowed:
        raise Refused(f"Cannot {action} content that is {content.status}")
    old, content.status = content.status, new.value
    content.reviewed_by, content.reviewed_at = professor_id, now()
    if new == C.PUBLISHED:
        content.published_at = now()
        lecture = db.get(Lecture, content.lecture_id)
        if lecture.course_id is not None:
            what = "Summary" if content.content_type == ContentType.SUMMARY.value else "Explanation"
            title = content.body.get("title") or lecture.title
            notifications.add(db, notifications.students_of(db, lecture.course_id), "PUBLISHED", f"{what}: {title}",
                              {"lecture_id": str(lecture.lecture_id), "content_id": str(content.content_id),
                               "course_id": str(lecture.course_id)})
    if new == C.REJECTED:
        content.review_note = note
    audit(db, f"CONTENT_{new.value}", professor_id, "generated_educational_content", content_id, {"from": old})
    db.commit()
    return content
