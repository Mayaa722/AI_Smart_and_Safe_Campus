"""HTTP routes of the Education module (Website 1).

/education/professor/...   lectures, files, AI content and its review
/education/student/...     published content, own files, tutor, practice quizzes, own progress
/education/jobs/{id}       state of an AI request, only for the user who started it

Routes that use AI answer 202 with a job; ask the job route until its state is DONE or FAILED.
"""
import logging
import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import limits
from app.core.dependencies import AuthContext, require
from app.core.models import Role, Student, Website
from app.database import get_db
from app.education import (ai, dalil, gradebook, jobs, lectures, own_files, participants, sharing, student,
                           study_days, study_timer)
from app.education.models import (ContentType, GeneratedEducationalContent, Lecture, LectureConcept, LectureMaterial,
                                  TutorMode)

logger = logging.getLogger(__name__)
professor_only = require(Website.CAMPUS, Role.PROFESSOR)
student_only = require(Website.CAMPUS, Role.STUDENT)
professor_or_student = require(Website.CAMPUS, Role.PROFESSOR, Role.STUDENT)

professor_router = APIRouter(prefix="/education/professor", tags=["education: professor"])
student_router = APIRouter(prefix="/education/student", tags=["education: student"])
jobs_router = APIRouter(prefix="/education/jobs", tags=["education: AI requests"])

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ACCEPTED = status.HTTP_202_ACCEPTED


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(lectures.Refused)
    async def refused(_: Request, error: lectures.Refused):
        return JSONResponse({"detail": str(error)}, status_code=error.status_code)

    @app.exception_handler(jobs.Busy)
    async def busy(_: Request, error: jobs.Busy):
        return JSONResponse({"detail": str(error)}, status_code=status.HTTP_409_CONFLICT)


def send_file(data: bytes, media_type: str, file_name: str) -> Response:
    """A PDF opens in the browser, everything else is downloaded."""
    show = "inline" if media_type == "application/pdf" else "attachment"
    return Response(data, media_type=media_type, headers={
        "Content-Disposition": f"{show}; filename*=UTF-8''{quote(file_name, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@jobs_router.get("/current")
def current_job(auth: AuthContext = Depends(professor_or_student)):
    """{"job": null} when nothing is running."""
    job = jobs.current(auth.user.user_id)
    return {"job": job and job.view()}


@jobs_router.get("/{job_id}")
def job_state(job_id: uuid.UUID, auth: AuthContext = Depends(professor_or_student)):
    job = jobs.get(job_id, auth.user.user_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown request")
    return job.view()


def course_view(course) -> dict:
    """picture: None means the drawing chosen from the course name; UPLOAD means GET /education/courses/{id}/picture,
    and picture_version changes with each new upload."""
    version = course.picture_uri.rsplit("_", 1)[-1].split(".")[0] if course.picture_uri else None
    return {"course_id": str(course.course_id), "code": course.code, "title": course.title,
            "picture": course.picture, "picture_version": version}


# ---------- professor ----------

class LectureIn(BaseModel):
    title: Title


class ContentIn(BaseModel):
    content_type: ContentType
    writer: Literal["gemini", "luna"] | None = None  # the page's Free / Paid switch; None = AI settings
    topic: Title | None = None
    # after a rejection: what the professor wants changed, shown on the new draft
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @model_validator(mode="after")
    def topic_for_explanations(self):
        if (self.content_type == ContentType.EXPLANATION) != (self.topic is not None):
            raise ValueError("Give a topic for an EXPLANATION, and none for a SUMMARY")
        return self


class ReviewIn(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class WriterIn(BaseModel):
    writer: Literal["gemini", "luna"] | None = None
    students_may_choose: bool | None = None  # "Let students choose Free or Paid"


class PageWriterIn(BaseModel):
    writer: Literal["gemini", "luna"] | None = None  # the page's Free / Paid switch; None = AI settings


def page_writer(auth: AuthContext, requested: str | None) -> str | None:
    """The page's Free / Paid switch. The server refuses paid from a student unless a professor allows it."""
    try:
        return ai.page_writer(requested, auth.role == Role.PROFESSOR)
    except PermissionError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from None
    except ai.AIError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None


@professor_router.get("/ai-settings")
def ai_settings(auth: AuthContext = Depends(professor_only)):
    """Which AI writes (free gemini or paid luna), the key states (never a key) and today's paid calls."""
    return ai.ai_settings()


@professor_router.put("/ai-settings")
def choose_ai(body: WriterIn, auth: AuthContext = Depends(professor_only)):
    """Changes the writer at once, without a restart; work that already started keeps its writer."""
    if body.writer:
        try:
            ai.choose(body.writer)
        except ai.AIError as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from None
        logger.info("AI writer changed to %s by a professor", body.writer)
    if body.students_may_choose is not None:
        ai.set_students_may_choose(body.students_may_choose)
        logger.info("Students may choose Free or Paid: %s", body.students_may_choose)
    return ai.ai_settings()


@professor_router.get("/ai-choice")
def professor_ai_choice(auth: AuthContext = Depends(professor_only)):
    """For the Free / Paid switch on the pages that use AI. Professors always see it."""
    return {**ai.choice(), "can_choose": True}


@professor_router.get("/courses")
def professor_courses(auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    return [course_view(c) for c in lectures.my_courses(db, auth.user.user_id)]


@professor_router.get("/courses/{course_id}/lectures")
def professor_lectures(course_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                       db: Session = Depends(get_db)):
    lectures.my_course(db, auth.user.user_id, course_id)
    rows = list(db.scalars(select(Lecture).where(Lecture.course_id == course_id).order_by(Lecture.sequence)))
    gradebook.opened(db, auth.user.user_id, course_id)
    return [lectures.lecture_view(row) for row in rows]


@professor_router.post("/courses/{course_id}/lectures", status_code=status.HTTP_201_CREATED)
def add_lecture(course_id: uuid.UUID, body: LectureIn, auth: AuthContext = Depends(professor_only),
                db: Session = Depends(get_db)):
    return lectures.lecture_view(lectures.add_lecture(db, auth.user.user_id, course_id, body.title))


@professor_router.get("/lectures/{lecture_id}")
def professor_lecture(lecture_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                      db: Session = Depends(get_db)):
    """The lecture with its files, concepts and AI content in every status."""
    lecture = lectures.my_lecture(db, auth.user.user_id, lecture_id)
    files = db.scalars(select(LectureMaterial).where(LectureMaterial.lecture_id == lecture_id)
                       .order_by(LectureMaterial.uploaded_at.desc()))
    concepts = db.scalars(select(LectureConcept).where(LectureConcept.lecture_id == lecture_id)
                          .order_by(LectureConcept.name))
    content = db.scalars(select(GeneratedEducationalContent).where(
        GeneratedEducationalContent.lecture_id == lecture_id).order_by(GeneratedEducationalContent.created_at.desc()))
    return {**lectures.lecture_view(lecture), "materials": [lectures.material_view(m) for m in files],
            "concepts": [{"concept_id": str(c.concept_id), "name": c.name, "definition": c.definition,
                          "slides": ai.slides_of(c.citations)} for c in concepts],
            "content": [lectures.content_view(c) for c in content]}


@professor_router.post("/lectures/{lecture_id}/materials", status_code=ACCEPTED)
def upload_material(lecture_id: uuid.UUID, file: UploadFile = File(), auth: AuthContext = Depends(professor_only),
                    db: Session = Depends(get_db)):
    """Saves a PDF, PPTX or DOCX and starts processing it."""
    material = lectures.save_file(db, auth.user.user_id, lecture_id, file)
    try:
        job = lectures.process(auth.user.user_id, material)
    except jobs.Busy:
        job = None  # saved as UPLOADED: start it later with /process
    return {"material": lectures.material_view(material), "job": job}


@professor_router.get("/materials/{material_id}/file", response_class=Response)
def professor_file(material_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """The professor's own uploaded file, as it was uploaded (the lecture page's "Open the file")."""
    material = lectures.my_material(db, auth.user.user_id, material_id)
    path = lectures.file_path(material)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This file is no longer stored")
    return send_file(path.read_bytes(), material.media_type, material.file_name)


@professor_router.post("/materials/{material_id}/process", status_code=ACCEPTED)
def process_material(material_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                     db: Session = Depends(get_db)):
    """Process again after a failure, or to fill in slide descriptions or concepts that are missing."""
    return lectures.process(auth.user.user_id, lectures.my_material(db, auth.user.user_id, material_id))


@professor_router.post("/lectures/{lecture_id}/content", status_code=ACCEPTED)
def generate_content(lecture_id: uuid.UUID, body: ContentIn, auth: AuthContext = Depends(professor_only),
                     db: Session = Depends(get_db)):
    """Writes a summary, or an explanation of a topic. Checked by a second AI model before it is saved."""
    return lectures.generate(db, auth.user.user_id, lecture_id, body.content_type, body.topic, body.note,
                             writer=page_writer(auth, body.writer))


@professor_router.get("/content/{content_id}")
def professor_content(content_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                      db: Session = Depends(get_db)):
    return lectures.content_view(lectures.my_content(db, auth.user.user_id, content_id))


@professor_router.post("/content/{content_id}/{action}")
def review_content(content_id: uuid.UUID, action: Literal["approve", "publish", "reject"],
                   body: ReviewIn | None = None, auth: AuthContext = Depends(professor_only),
                   db: Session = Depends(get_db)):
    """VALIDATED -> approve -> APPROVED -> publish -> PUBLISHED. reject also takes published content back, and can
    say what should change."""
    note = body.note if body and action == "reject" else None
    return lectures.content_view(lectures.review(db, auth.user.user_id, content_id, action, note))


# ---------- student ----------

class SessionIn(BaseModel):
    mode: TutorMode = TutorMode.DIRECT
    level: int | None = Field(default=None, ge=1, le=5)  # Dalil's five books; ignored while the setting is off


class QuoteIn(BaseModel):
    """Read mode: the selected part and the text it comes from, a summary or explanation, or a tutor answer in the
    same chat. The server checks both, and takes the slides from its own citations."""
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    content_id: uuid.UUID | None = None
    message_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def one_source(self):
        if (self.content_id is None) == (self.message_id is None):
            raise ValueError("Give content_id or message_id")
        return self


class MessageIn(BaseModel):
    text: Question
    writer: Literal["gemini", "luna"] | None = None  # the page's Free / Paid switch; None = AI settings
    # "Ask about this question" after a quiz: both ids
    attempt_id: uuid.UUID | None = None
    question_id: uuid.UUID | None = None
    quote: QuoteIn | None = None

    @model_validator(mode="after")
    def both_or_none(self):
        if (self.attempt_id is None) != (self.question_id is None):
            raise ValueError("Give both attempt_id and question_id, or none")
        return self


class PracticeIn(BaseModel):
    questions: int = Field(default=8, ge=3, le=15)
    writer: Literal["gemini", "luna"] | None = None  # the page's Free / Paid switch; None = AI settings
    topic: Title | None = None


class AnswerIn(BaseModel):
    question_id: uuid.UUID
    option_id: uuid.UUID


class SubmitIn(BaseModel):
    answers: list[AnswerIn] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def one_answer_per_question(self):
        if len({a.question_id for a in self.answers}) != len(self.answers):
            raise ValueError("Give one answer per question")
        return self


@student_router.get("/courses")
def student_courses(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    from app.education.overview import student_courses as with_details
    participants.link(db, Student.user_id == auth.user.user_id)  # lists uploaded before the account existed
    return with_details(db, auth.user.user_id)


@student_router.get("/courses/{course_id}/lectures")
def student_lectures(course_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Only lectures with at least one published item."""
    return student.lectures(db, auth.user.user_id, course_id)


@student_router.get("/lectures/{lecture_id}")
def student_lecture(lecture_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    from app.education.overview import published_with_approver
    lecture, content = student.open_lecture(db, auth.user.user_id, lecture_id)
    return {**lectures.lecture_view(lecture), "files": [student.file_view(m) for m in student.files(db, lecture, content)],
            "content": published_with_approver(db, content)}


@student_router.get("/files/{file_id}", response_class=Response)
def original_file(file_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """The lecture file, without speaker notes, hidden slides and comments (see sharing.py).
    A PDF opens in the browser, PPTX and DOCX are downloaded."""
    material = student.open_file(db, auth.user.user_id, file_id)
    path = lectures.file_path(material)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This file is no longer stored")
    try:
        # a student's own file (uploaded_by is empty) comes back as it was uploaded
        data = sharing.student_copy(path) if material.uploaded_by else path.read_bytes()
    except sharing.NotShareable as error:
        logger.warning("Lecture file %s cannot be shared: %s", file_id, error)
        raise HTTPException(status.HTTP_409_CONFLICT, "This file cannot be shared safely. Ask your professor for a PDF.")
    return send_file(data, material.media_type, material.file_name)


@student_router.get("/own-files")
def own_file_list(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return own_files.all_files(db, auth.user.user_id)


@student_router.post("/own-files", status_code=ACCEPTED)
def add_own_file(file: UploadFile = File(), title: Title | None = Form(default=None),
                 auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Saves the student's own PDF, PPTX or DOCX, private to them, and starts reading it. Its lecture_id works in the
    lecture, tutor and quiz routes."""
    lecture, material = own_files.add(db, auth.user.user_id, file, title)
    try:
        job = lectures.process(auth.user.user_id, material)
    except jobs.Busy:
        job = None  # saved as UPLOADED: start it later with /process
    return {"lecture": own_files.view(lecture, material), "job": job}


@student_router.post("/own-files/{lecture_id}/process", status_code=ACCEPTED)
def process_own_file(lecture_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return own_files.process(db, auth.user.user_id, lecture_id)


@student_router.post("/own-files/{lecture_id}/summary", status_code=ACCEPTED)
def summarize_own_file(lecture_id: uuid.UUID, body: PageWriterIn | None = None,
                       auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """An AI summary that passed the automatic checks but that no professor reviewed."""
    return own_files.summarize(db, auth.user.user_id, lecture_id, writer=page_writer(auth, body and body.writer))


@student_router.get("/ai-choice")
def student_ai_choice(auth: AuthContext = Depends(student_only)):
    """Students see the Free / Paid switch only when a professor lets them."""
    return {**ai.choice(), "can_choose": ai.students_may_choose}


@student_router.delete("/own-files/{lecture_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_own_file(lecture_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    own_files.remove(db, auth.user.user_id, lecture_id)


@student_router.get("/progress")
def my_progress(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """The student's own practice results, for their dashboard. No other role can ask for them."""
    return own_files.progress(db, auth.user.user_id)


@student_router.get("/lectures/{lecture_id}/concepts")
def practised_concepts(lecture_id: uuid.UUID, auth: AuthContext = Depends(student_only),
                       db: Session = Depends(get_db)):
    """The student's own weak and strong concepts, from practice quizzes. Weak ones say what to read again."""
    return student.concepts_practised(db, auth.user.user_id, lecture_id)


@student_router.post("/lectures/{lecture_id}/tutor", status_code=status.HTTP_201_CREATED)
def start_tutor(lecture_id: uuid.UUID, body: SessionIn, auth: AuthContext = Depends(student_only),
                db: Session = Depends(get_db)):
    return student.session_view(student.start_session(db, auth.user.user_id, lecture_id, body.mode, body.level))


@student_router.get("/lectures/{lecture_id}/tutor")
def tutor_sessions(lecture_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return [student.session_view(s) for s in student.my_sessions(db, auth.user.user_id, lecture_id)]


@student_router.get("/tutor/{session_id}")
def tutor_history(session_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    session = student.my_session(db, auth.user.user_id, session_id)
    return {**student.session_view(session),
            "messages": [student.message_view(m) for m in student.messages(db, session_id)]}


@student_router.post("/tutor/{session_id}/messages", status_code=ACCEPTED)
def ask_tutor(session_id: uuid.UUID, body: MessageIn, auth: AuthContext = Depends(student_only),
              db: Session = Depends(get_db)):
    return student.ask(db, auth.user.user_id, session_id, body.text, body.attempt_id, body.question_id,
                       body.quote and body.quote.model_dump(), writer=page_writer(auth, body.writer))


@student_router.get("/tutor/{session_id}/answers/{message_id}/page")
def tutor_answer_page(session_id: uuid.UUID, message_id: uuid.UUID, auth: AuthContext = Depends(student_only),
                      db: Session = Depends(get_db)):
    """The open book's lecture side for one answer: the cited page, and the lit line only if code found that sentence
    in the lecture text (and the setting is on). Not covered: no page."""
    session = student.my_session(db, auth.user.user_id, session_id)
    lecture, content = student.open_lecture(db, auth.user.user_id, session.lecture_id)
    material = db.get(LectureMaterial, student.study_material(db, lecture, content))
    return dalil.page_of(db, session, message_id, ai.load_document(lectures.doc_id(material)))


@student_router.get("/dalil")
def dalil_state(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Whether the student saw Dalil's first visit, and which Dalil parts are switched on."""
    return dalil.state(db, auth.user.user_id)


@student_router.post("/dalil/seen", status_code=status.HTTP_204_NO_CONTENT)
def dalil_seen(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    dalil.mark_seen(db, auth.user.user_id)


@student_router.delete("/tutor/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tutor_chat(session_id: uuid.UUID, auth: AuthContext = Depends(student_only),
                      db: Session = Depends(get_db)):
    db.delete(student.my_session(db, auth.user.user_id, session_id))  # its messages go with it
    db.commit()


@student_router.post("/lectures/{lecture_id}/quizzes", status_code=ACCEPTED)
def new_practice_quiz(lecture_id: uuid.UUID, body: PracticeIn, auth: AuthContext = Depends(student_only),
                      db: Session = Depends(get_db)):
    return student.new_quiz(db, auth.user.user_id, lecture_id, body.questions, body.topic,
                            writer=page_writer(auth, body.writer))


@student_router.get("/lectures/{lecture_id}/quizzes")
def practice_quizzes(lecture_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return student.my_quizzes(db, auth.user.user_id, lecture_id)


@student_router.get("/quizzes/{quiz_id}")
def practice_quiz(quiz_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Questions and options only, never the answers."""
    return student.quiz_view(student.my_quiz(db, auth.user.user_id, quiz_id))


@student_router.post("/quizzes/{quiz_id}/attempts", status_code=status.HTTP_201_CREATED)
def start_attempt(quiz_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Starts an attempt, or returns the one that is still open."""
    attempt = student.start_attempt(db, auth.user.user_id, quiz_id)
    return {"attempt_id": str(attempt.attempt_id), "quiz_id": str(quiz_id), "status": attempt.status,
            "started_at": attempt.started_at}


@student_router.post("/attempts/{attempt_id}/submit")
def submit_attempt(attempt_id: uuid.UUID, body: SubmitIn, auth: AuthContext = Depends(student_only),
                   db: Session = Depends(get_db)):
    """Grades the attempt. Only from now on the correct answers and explanations are shown."""
    return student.submit(db, auth.user.user_id, attempt_id, {a.question_id: a.option_id for a in body.answers})


class AnswerCheckIn(BaseModel):
    question_id: uuid.UUID
    option_id: uuid.UUID


@student_router.post("/attempts/{attempt_id}/check")
def check_answer(attempt_id: uuid.UUID, body: AnswerCheckIn, auth: AuthContext = Depends(student_only),
                 db: Session = Depends(get_db)):
    """One answer of the student's own practice quiz: saved and locked first, then its right answer is returned."""
    return student.check_answer(db, auth.user.user_id, attempt_id, body.question_id, body.option_id)


@student_router.get("/attempts/{attempt_id}/checked")
def checked_answers(attempt_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """The answers already locked in an open attempt, when the student comes back to the page."""
    return student.checked_answers(db, auth.user.user_id, attempt_id)


@student_router.get("/attempts/{attempt_id}")
def attempt_result(attempt_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return student.review(db, auth.user.user_id, attempt_id)


# ---------- the professor's tutor ----------

class ProfessorMessageIn(BaseModel):
    text: Question
    writer: Literal["gemini", "luna"] | None = None  # the page's Free / Paid switch; None = AI settings
    quote: QuoteIn | None = None


@professor_router.post("/lectures/{lecture_id}/tutor", status_code=status.HTTP_201_CREATED)
def professor_start_tutor(lecture_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                          db: Session = Depends(get_db)):
    """A chat about one lecture of the professor's own course. It can use drafts and hidden lectures, and only that
    professor can read it."""
    return student.session_view(student.professor_session_start(db, auth.user.user_id, lecture_id))


@professor_router.get("/lectures/{lecture_id}/tutor")
def professor_tutor_sessions(lecture_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                             db: Session = Depends(get_db)):
    return [student.session_view(s) for s in student.professor_sessions(db, auth.user.user_id, lecture_id)]


@professor_router.get("/tutor/{session_id}")
def professor_tutor_history(session_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                            db: Session = Depends(get_db)):
    session = student.professor_session(db, auth.user.user_id, session_id)
    return {**student.session_view(session),
            "messages": [student.message_view(m) for m in student.messages(db, session_id)]}


@professor_router.post("/tutor/{session_id}/messages", status_code=ACCEPTED)
def professor_ask_tutor(session_id: uuid.UUID, body: ProfessorMessageIn, auth: AuthContext = Depends(professor_only),
                        db: Session = Depends(get_db)):
    return student.professor_ask(db, auth.user.user_id, session_id, body.text, body.quote and body.quote.model_dump(),
                                 writer=page_writer(auth, body.writer))


@professor_router.delete("/tutor/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def professor_delete_tutor_chat(session_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                                db: Session = Depends(get_db)):
    db.delete(student.professor_session(db, auth.user.user_id, session_id))
    db.commit()


class RoundIn(BaseModel):
    round_id: uuid.UUID
    lecture_id: uuid.UUID
    minutes: int = Field(ge=limits.TIMER_STUDY_MIN, le=limits.TIMER_STUDY_MAX)
    ended_at: datetime


@student_router.get("/timer")
def timer_limits(auth: AuthContext = Depends(student_only)):
    """The study timer's limits, from the one settings file."""
    return study_timer.timer_limits()


@student_router.post("/study-rounds", status_code=status.HTTP_201_CREATED)
def save_study_round(body: RoundIn, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """One finished round of the study timer. Sent twice, saved once."""
    return study_timer.save_round(db, auth.user.user_id, body.round_id, body.lecture_id, body.minutes, body.ended_at)


@student_router.get("/study-time")
def my_study_time(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """This week's finished rounds by day and by course. Only the student's own."""
    return study_timer.study_time(db, auth.user.user_id)


@student_router.get("/study-days")
def my_study_days(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """This month's Cairo days with a finished quiz, a Tutor question or a finished timer round. Only the student's."""
    return study_days.study_days(db, auth.user.user_id)
