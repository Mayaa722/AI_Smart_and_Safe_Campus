"""A student's own study files, and the student's own progress.

An own file is a lecture with an owner and no course, holding one uploaded file. Only the owner can open it: every
route for professors starts from a course, and student.open_lecture() checks the owner. It is read like a
professor's file, so the tutor and the practice quizzes work on it. Its AI summary passes the same automatic checks,
but no professor reviews it.
"""
import logging
import shutil
import uuid
from pathlib import PurePath

from fastapi import UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.education import ai, jobs, lectures
from app.education.lectures import Refused, doc_id, file_path, lecture_view, material_view
from app.education.models import (AssessmentResult, AttemptStatus, ContentType, Lecture, LectureConcept,
                                  LectureMaterial, MaterialStatus, QuestionEvaluation, Quiz, QuizAttempt, QuizMode,
                                  QuizQuestion, Sender, StudentAnswer, TutorMessage, TutorSession)
from app.education.student import open_lecture

logger = logging.getLogger(__name__)
MAX_FILES = 20   # per student: processing a file uses the free AI limit that everybody shares
WEAKEST = 5      # topics to review on the dashboard


# ---------- own files ----------

def mine(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> tuple[Lecture, LectureMaterial]:
    lecture = db.get(Lecture, lecture_id)
    if lecture is None or lecture.owner_id != student_id:
        raise Refused("Unknown file", 404)
    return lecture, db.scalar(select(LectureMaterial).where(LectureMaterial.lecture_id == lecture_id))


def view(lecture: Lecture, material: LectureMaterial) -> dict:
    return {**lecture_view(lecture), "file": material_view(material)}


def all_files(db: Session, student_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(Lecture, LectureMaterial)
                      .join(LectureMaterial, LectureMaterial.lecture_id == Lecture.lecture_id)
                      .where(Lecture.owner_id == student_id).order_by(LectureMaterial.uploaded_at.desc()))
    return [view(lecture, material) for lecture, material in rows]


def add(db: Session, student_id: uuid.UUID, file: UploadFile, title: str | None) -> tuple[Lecture, LectureMaterial]:
    if db.scalar(select(func.count()).select_from(Lecture).where(Lecture.owner_id == student_id)) >= MAX_FILES:
        raise Refused(f"You can keep up to {MAX_FILES} files of your own. Delete one first.")
    lecture_id = uuid.uuid4()
    material = lectures.store(file, lecture_id, None)
    lecture = Lecture(lecture_id=lecture_id, owner_id=student_id, sequence=1,
                      title=(title or PurePath(material.file_name).stem)[:200])
    db.add(lecture)
    db.flush()
    db.add(material)
    db.commit()
    return lecture, material


def process(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> dict:
    return lectures.process(student_id, mine(db, student_id, lecture_id)[1])


def summarize(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID, writer: str | None = None) -> dict:
    _, material = mine(db, student_id, lecture_id)
    if material.status != MaterialStatus.READY.value:
        raise Refused("This file is not ready yet. Wait until it is processed.")
    material_id = material.material_id
    return jobs.start(student_id, "SUMMARIZE_OWN_FILE",
                      lambda progress: lectures.write_content(None, material_id, ContentType.SUMMARY, None, progress),
                      about=lecture_id, steps=lectures.SUMMARY_STEPS, writer=writer)


def remove(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> None:
    """Removes the file with its summary, chats, quizzes and results."""
    lecture, material = mine(db, student_id, lecture_id)
    if material.status == MaterialStatus.PROCESSING.value:
        raise Refused("This file is being processed. Delete it when that is finished.")
    path, fingerprint = file_path(material), doc_id(material)
    db.execute(delete(Quiz).where(Quiz.lecture_id == lecture_id))
    db.delete(lecture)
    db.commit()
    # The processed copy is shared by everybody who uploaded the same file: it goes with the last one.
    used = db.scalar(select(LectureMaterial.material_id)
                     .where(LectureMaterial.storage_uri.contains(f"_{fingerprint}.", autoescape=True)).limit(1))
    try:
        path.unlink(missing_ok=True)
        if used is None:
            shutil.rmtree(ai.processed_folder(fingerprint), ignore_errors=True)
    except OSError as error:  # the student can no longer reach it; somebody has to clean it up by hand
        logger.error("A deleted study file is still on disk: %s", type(error).__name__)


# ---------- progress ----------

def _percent(score, best) -> int:
    return round(100 * float(score) / float(best)) if best else 0


def _can_open(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> bool:
    """False after the student left the course or the professor took the lecture back."""
    try:
        open_lecture(db, student_id, lecture_id)
        return True
    except Refused:
        return False


def progress(db: Session, student_id: uuid.UUID) -> dict:
    """Calculated from the student's own submitted practice quizzes when asked; nothing extra is stored."""
    practice = (QuizAttempt.student_id == student_id, QuizAttempt.status == AttemptStatus.SUBMITTED.value,
                Quiz.mode == QuizMode.SELF_PRACTICE.value)
    rows = db.execute(select(QuizAttempt, AssessmentResult, Lecture)
                      .join(Quiz, Quiz.quiz_id == QuizAttempt.quiz_id)
                      .join(Lecture, Lecture.lecture_id == Quiz.lecture_id)
                      .join(AssessmentResult, AssessmentResult.attempt_id == QuizAttempt.attempt_id)
                      .where(*practice).order_by(QuizAttempt.submitted_at)).all()
    quizzes = [{"attempt_id": str(a.attempt_id), "lecture_id": str(lecture.lecture_id), "lecture": lecture.title,
                "submitted_at": a.submitted_at, "score": float(r.score), "max_score": float(r.max_score),
                "percent": _percent(r.score, r.max_score)} for a, r, lecture in rows]

    by_lecture: dict[uuid.UUID, tuple[Lecture, list[int]]] = {}
    for (_, _, lecture), quiz in zip(rows, quizzes):
        by_lecture.setdefault(lecture.lecture_id, (lecture, []))[1].append(quiz["percent"])
    can_open = {lecture_id: _can_open(db, student_id, lecture_id) for lecture_id in by_lecture}

    answers: dict[uuid.UUID, tuple[LectureConcept, list[bool]]] = {}
    for concept, correct in db.execute(
            select(LectureConcept, QuestionEvaluation.correct)
            .join(QuizQuestion, QuizQuestion.concept_id == LectureConcept.concept_id)
            .join(StudentAnswer, StudentAnswer.question_id == QuizQuestion.question_id)
            .join(QuestionEvaluation, QuestionEvaluation.answer_id == StudentAnswer.answer_id)
            .join(QuizAttempt, QuizAttempt.attempt_id == StudentAnswer.attempt_id)
            .join(Quiz, Quiz.quiz_id == QuizAttempt.quiz_id).where(*practice)):
        answers.setdefault(concept.concept_id, (concept, []))[1].append(correct)
    weak = sorted(((sum(given) / len(given), concept, given) for concept, given in answers.values()
                   if sum(given) / len(given) < settings.weak_concept_below), key=lambda w: (w[0], w[1].name))

    totals = {
        "quizzes": len(quizzes),
        "average_percent": round(sum(q["percent"] for q in quizzes) / len(quizzes)) if quizzes else None,
        "tutor_questions": db.scalar(select(func.count()).select_from(TutorMessage)
                                     .join(TutorSession, TutorSession.session_id == TutorMessage.session_id)
                                     .where(TutorSession.student_id == student_id,
                                            TutorMessage.sender == Sender.STUDENT.value)),
        "own_files": db.scalar(select(func.count()).select_from(Lecture).where(Lecture.owner_id == student_id))}
    return {
        "totals": totals,
        "quizzes": quizzes,
        "lectures": [{"lecture_id": str(lecture.lecture_id), "title": lecture.title,
                      "course_id": str(lecture.course_id) if lecture.course_id else None,
                      "own": lecture.owner_id is not None, "quizzes": len(given),
                      "average_percent": round(sum(given) / len(given)), "can_open": can_open[lecture.lecture_id]}
                     for lecture, given in by_lecture.values()],
        "review": [{"topic": concept.name, "lecture_id": str(concept.lecture_id),
                    "lecture": by_lecture[concept.lecture_id][0].title, "answered": len(given), "correct": sum(given),
                    "can_open": can_open[concept.lecture_id]} for _, concept, given in weak[:WEAKEST]]}
