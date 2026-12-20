"""HTTP routes for managing courses: the lecture list, students, exams, assignments, grades and announcements."""
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import AuthContext
from app.core.service import audit
from app.database import get_db
from app.education import gradebook, lectures, participants
from app.education.lectures import Refused
from app.education.models import Course, CourseAssignment, ItemKind, Submission
from app.education.router import Title, course_view, professor_only, send_file, student_only
from app.education.sheets import Row

professor_courses_router = APIRouter(prefix="/education/professor", tags=["education: courses, professor"])
student_courses_router = APIRouter(prefix="/education/student", tags=["education: courses, student"])

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)]
Points = Annotated[Decimal, Field(gt=0, le=1000, decimal_places=2)]
CREATED, NO_CONTENT = status.HTTP_201_CREATED, status.HTTP_204_NO_CONTENT


class CourseIn(BaseModel):
    code: Code
    title: Title


class LectureChange(BaseModel):
    title: Title | None = None
    course_id: uuid.UUID | None = None


class StudentIn(BaseModel):
    student_number: str = Field(max_length=100)
    name: str = Field(max_length=200)
    email: str = Field(max_length=300)


class ItemIn(BaseModel):
    kind: ItemKind
    title: Title
    instructions: LongText = ""
    due_at: AwareDatetime | None = None
    max_score: Points = Decimal(100)


class ItemChange(BaseModel):
    title: Title = None
    instructions: LongText = None
    due_at: AwareDatetime | None = None
    max_score: Points = None


class GradeIn(BaseModel):
    participant_id: uuid.UUID
    score: Decimal | None
    feedback: LongText | None = None


class GradesIn(BaseModel):
    grades: list[GradeIn] = Field(min_length=1, max_length=2000)


class AnnouncementIn(BaseModel):
    title: Title
    text: Annotated[LongText, Field(min_length=1)]


# ---------- professor: courses and lectures ----------

def _commit_course(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Refused("Another course already has this code") from None


@professor_courses_router.post("/courses", status_code=CREATED)
def add_course(body: CourseIn, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """The professor who creates a course teaches it."""
    course = Course(course_id=uuid.uuid4(), code=body.code, title=body.title)
    db.add(course)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Refused("Another course already has this code") from None
    db.add(CourseAssignment(course_id=course.course_id, professor_id=auth.user.user_id))
    audit(db, "COURSE_CREATED", auth.user.user_id, "course", course.course_id)
    _commit_course(db)
    return course_view(course)


@professor_courses_router.put("/courses/{course_id}")
def rename_course(course_id: uuid.UUID, body: CourseIn, auth: AuthContext = Depends(professor_only),
                  db: Session = Depends(get_db)):
    course = lectures.my_course(db, auth.user.user_id, course_id)
    course.code, course.title = body.code, body.title
    audit(db, "COURSE_RENAMED", auth.user.user_id, "course", course_id)
    _commit_course(db)
    return course_view(course)


@professor_courses_router.patch("/lectures/{lecture_id}")
def change_lecture(lecture_id: uuid.UUID, body: LectureChange, auth: AuthContext = Depends(professor_only),
                   db: Session = Depends(get_db)):
    """Renames the lecture or moves it to another course."""
    return lectures.lecture_view(lectures.change_lecture(db, auth.user.user_id, lecture_id, body.title, body.course_id))


@professor_courses_router.post("/lectures/{lecture_id}/{action}")
def hide_lecture(lecture_id: uuid.UUID, action: Literal["hide", "restore"],
                 auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """hide = the website's "delete": students cannot open the lecture, nothing is lost."""
    return lectures.lecture_view(lectures.hide_lecture(db, auth.user.user_id, lecture_id, action == "hide"))


# ---------- professor: students ----------

@professor_courses_router.post("/courses/{course_id}/participants")
def add_student(course_id: uuid.UUID, body: StudentIn, auth: AuthContext = Depends(professor_only),
                db: Session = Depends(get_db)):
    row = Row(1, {"number": body.student_number.strip(), "name": body.name.strip(), "email": body.email})
    result = participants.add(db, auth.user.user_id, course_id, [row])
    if result["errors"]:
        raise Refused(result["errors"][0]["problem"], 422)
    return result


@professor_courses_router.post("/courses/{course_id}/participants/import")
def import_students(course_id: uuid.UUID, file: UploadFile = File(), auth: AuthContext = Depends(professor_only),
                    db: Session = Depends(get_db)):
    """An Excel or CSV list with the columns Student ID, Name (or First name and Last name) and Email."""
    return participants.import_file(db, auth.user.user_id, course_id, file)


@professor_courses_router.delete("/participants/{participant_id}", status_code=NO_CONTENT)
def remove_student(participant_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                   db: Session = Depends(get_db)):
    participants.remove(db, auth.user.user_id, participant_id)


# ---------- professor: exams, assignments and grades ----------

@professor_courses_router.get("/courses/{course_id}/gradebook")
def gradebook_of(course_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """The students of the course with their grades and handed-in files, and all exams and assignments."""
    return gradebook.gradebook(db, auth.user.user_id, course_id)


@professor_courses_router.post("/courses/{course_id}/items", status_code=CREATED)
def add_item(course_id: uuid.UUID, body: ItemIn, auth: AuthContext = Depends(professor_only),
             db: Session = Depends(get_db)):
    values = {**body.model_dump(), "kind": body.kind.value}
    return gradebook.item_view(gradebook.add_item(db, auth.user.user_id, course_id, values))


@professor_courses_router.patch("/items/{item_id}")
def change_item(item_id: uuid.UUID, body: ItemChange, auth: AuthContext = Depends(professor_only),
                db: Session = Depends(get_db)):
    return gradebook.item_view(gradebook.change_item(db, auth.user.user_id, item_id,
                                                     body.model_dump(exclude_unset=True)))


@professor_courses_router.delete("/items/{item_id}", status_code=NO_CONTENT)
def delete_item(item_id: uuid.UUID, with_grades: bool = False, auth: AuthContext = Depends(professor_only),
                db: Session = Depends(get_db)):
    """Refused while there are grades or files, unless with_grades=true: then they are deleted too."""
    gradebook.delete_item(db, auth.user.user_id, item_id, with_grades)


@professor_courses_router.put("/items/{item_id}/grades", status_code=NO_CONTENT)
def save_grades(item_id: uuid.UUID, body: GradesIn, auth: AuthContext = Depends(professor_only),
                db: Session = Depends(get_db)):
    gradebook.save_grades(db, auth.user.user_id, item_id, body.grades)


@professor_courses_router.post("/items/{item_id}/grades/import")
def import_grades(item_id: uuid.UUID, file: UploadFile = File(), auth: AuthContext = Depends(professor_only),
                  db: Session = Depends(get_db)):
    """An Excel or CSV list with the columns Student ID (or Email) and Grade, and Feedback if wanted."""
    return gradebook.import_grades(db, auth.user.user_id, item_id, file)


@professor_courses_router.post("/items/{item_id}/{action}")
def publish_grades(item_id: uuid.UUID, action: Literal["publish", "unpublish"],
                   auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    return gradebook.item_view(gradebook.publish(db, auth.user.user_id, item_id, action == "publish"))


def _send(submission: Submission) -> Response:
    path = lectures.file_path(submission)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This file is no longer stored")
    return send_file(path.read_bytes(), submission.media_type, submission.file_name)


@professor_courses_router.get("/submissions/{submission_id}", response_class=Response)
def submitted_file(submission_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                   db: Session = Depends(get_db)):
    return _send(gradebook.open_submission(db, submission_id, professor_id=auth.user.user_id))


# ---------- announcements ----------

@professor_courses_router.get("/courses/{course_id}/announcements")
def course_announcements(course_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                         db: Session = Depends(get_db)):
    lectures.my_course(db, auth.user.user_id, course_id)
    return gradebook.announcements(db, course_id)


@professor_courses_router.post("/courses/{course_id}/announcements", status_code=NO_CONTENT)
def announce(course_id: uuid.UUID, body: AnnouncementIn, auth: AuthContext = Depends(professor_only),
             db: Session = Depends(get_db)):
    gradebook.announce(db, auth.user.user_id, course_id, body.title, body.text)


@professor_courses_router.delete("/announcements/{announcement_id}", status_code=NO_CONTENT)
def delete_announcement(announcement_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                        db: Session = Depends(get_db)):
    gradebook.delete_announcement(db, auth.user.user_id, announcement_id)


# ---------- student ----------

@student_courses_router.get("/courses/{course_id}")
def student_course(course_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Announcements, exams and assignments with the student's own files and published grades, and who is in the
    course (names only)."""
    return gradebook.student_course(db, auth.user.user_id, course_id)


@student_courses_router.get("/deadlines")
def deadlines(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return gradebook.deadlines(db, auth.user.user_id)


@student_courses_router.post("/items/{item_id}/submission")
def hand_in(item_id: uuid.UUID, file: UploadFile = File(), auth: AuthContext = Depends(student_only),
            db: Session = Depends(get_db)):
    """A PDF, PPTX or DOCX. Handing in again replaces the file."""
    return gradebook.hand_in(db, auth.user.user_id, item_id, file)


@student_courses_router.get("/submissions/{submission_id}", response_class=Response)
def my_submitted_file(submission_id: uuid.UUID, auth: AuthContext = Depends(student_only),
                      db: Session = Depends(get_db)):
    return _send(gradebook.open_submission(db, submission_id, student_id=auth.user.user_id))
