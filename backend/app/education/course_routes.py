"""HTTP routes for managing courses: the lecture list, students, exams, assignments, grades and announcements."""
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import AuthContext
from app.core.service import audit
from app.database import get_db
from app.education import gradebook, lectures, notifications, overview, participants, pictures
from app.education.lectures import Refused
from app.education.models import Course, CourseAssignment, CoursePicture, HandIn, ItemKind, ReviewFrom
from app.education.router import Title, course_view, professor_only, professor_or_student, send_file, student_only
from app.education.sheets import Row

professor_courses_router = APIRouter(prefix="/education/professor", tags=["education: courses, professor"])
student_courses_router = APIRouter(prefix="/education/student", tags=["education: courses, student"])
shared_router = APIRouter(prefix="/education", tags=["education: professor and student"])

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)]
Points = Annotated[Decimal, Field(gt=0, le=1000, decimal_places=2)]
CREATED, NO_CONTENT = status.HTTP_201_CREATED, status.HTTP_204_NO_CONTENT


class CourseIn(BaseModel):
    code: Code
    title: Title


class PictureIn(BaseModel):
    picture: CoursePicture | None = None  # None: the drawing chosen from the course name


class LectureChange(BaseModel):
    title: Title | None = None
    course_id: uuid.UUID | None = None


class StudentIn(BaseModel):
    student_number: str = Field(max_length=100)
    name: str = Field(max_length=200)
    email: str = Field(max_length=300)


class QuestionIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    options: list[Annotated[str, StringConstraints(max_length=500)]] = Field(min_length=2, max_length=8)
    correct: int = Field(ge=0)
    points: Points = Decimal(1)


class ItemIn(BaseModel):
    kind: ItemKind
    title: Title
    instructions: LongText = ""
    due_at: AwareDatetime | None = None
    max_score: Points = Decimal(100)
    show: bool = True  # False: saved as a draft, students get nothing
    hand_in: HandIn = HandIn.FILE
    review_from: ReviewFrom = ReviewFrom.GRADES_SHOWN
    questions: list[QuestionIn] | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def questions_only_for_questions(self):
        if self.questions and self.hand_in != HandIn.QUESTIONS:
            raise ValueError("Questions are only for an assignment answered in Nexora")
        return self


class ItemChange(BaseModel):
    title: Title = None
    instructions: LongText = None
    due_at: AwareDatetime | None = None
    max_score: Points = None
    show: bool = None
    hand_in: HandIn = None
    review_from: ReviewFrom = None
    questions: list[QuestionIn] | None = Field(default=None, max_length=50)


class CommentIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class AnswersIn(BaseModel):
    answers: dict[uuid.UUID, int] = Field(min_length=1, max_length=50)


class ReadIn(BaseModel):
    ids: list[uuid.UUID] | None = Field(default=None, max_length=200)  # None: all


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


@professor_courses_router.put("/courses/{course_id}/picture")
def choose_picture(course_id: uuid.UUID, body: PictureIn, auth: AuthContext = Depends(professor_only),
                   db: Session = Depends(get_db)):
    """A drawing, or None for the one chosen from the course name."""
    return course_view(pictures.choose_drawing(db, auth.user.user_id, course_id, body.picture and body.picture.value))


@professor_courses_router.post("/courses/{course_id}/picture")
def upload_picture(course_id: uuid.UUID, file: UploadFile = File(), auth: AuthContext = Depends(professor_only),
                   db: Session = Depends(get_db)):
    """The professor's own JPG or PNG, up to 2 MB."""
    return course_view(pictures.upload(db, auth.user.user_id, course_id, file))


@shared_router.get("/courses/{course_id}/picture", response_class=Response)
def course_picture(course_id: uuid.UUID, auth: AuthContext = Depends(professor_or_student),
                   db: Session = Depends(get_db)):
    data, media_type = pictures.open_picture(db, auth.user.user_id, auth.user.role, course_id)
    return Response(data, media_type=media_type, headers={"Cache-Control": "private, max-age=86400",
                                                         "X-Content-Type-Options": "nosniff"})


@professor_courses_router.get("/overview")
def professor_dashboard(auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """Drafts waiting for review, courses (opened most recently first) with their numbers, and work to grade."""
    return overview.professor_overview(db, auth.user.user_id)


@professor_courses_router.get("/items")
def professor_calendar(auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """Every exam and assignment of the professor's courses, drafts too, with how many handed in and graded."""
    return overview.professor_items(db, auth.user.user_id)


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
    values = {**body.model_dump(), "kind": body.kind.value, "hand_in": body.hand_in.value,
              "review_from": body.review_from.value}
    return gradebook.item_view(gradebook.add_item(db, auth.user.user_id, course_id, values))


@professor_courses_router.get("/items/{item_id}")
def professor_item(item_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """For editing: the item with its questions and right answers, and whether work was handed in already."""
    item = gradebook.my_item(db, auth.user.user_id, item_id)
    return {**gradebook.item_view(item), "course": gradebook._course_name(db, item.course_id),
            "questions": [gradebook.question_view(q, True) for q in gradebook.questions_of(db, item_id)],
            "has_work": gradebook._has_work(db, item_id)}


@professor_courses_router.patch("/items/{item_id}")
def change_item(item_id: uuid.UUID, body: ItemChange, auth: AuthContext = Depends(professor_only),
                db: Session = Depends(get_db)):
    values = body.model_dump(exclude_unset=True)
    for name in ("hand_in", "review_from"):
        if values.get(name) is not None:
            values[name] = values[name].value
    return gradebook.item_view(gradebook.change_item(db, auth.user.user_id, item_id, values))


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


@professor_courses_router.put("/items/{item_id}/file")
def attach_item_file(item_id: uuid.UUID, file: UploadFile = File(), auth: AuthContext = Depends(professor_only),
                     db: Session = Depends(get_db)):
    """The professor's own file for the assignment (PDF, PPTX or DOCX). Replaces the one before."""
    return gradebook.item_view(gradebook.attach_file(db, auth.user.user_id, item_id, file))


@professor_courses_router.delete("/items/{item_id}/file")
def remove_item_file(item_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    return gradebook.item_view(gradebook.attach_file(db, auth.user.user_id, item_id, None))


@professor_courses_router.get("/items/{item_id}/file", response_class=Response)
def professor_item_file(item_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                        db: Session = Depends(get_db)):
    return _send(gradebook.item_file(db, item_id, professor_id=auth.user.user_id))


@professor_courses_router.get("/items/{item_id}/work")
def handed_in_work(item_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    """Every student of the course with what they handed in, when, and the grade."""
    return gradebook.work(db, auth.user.user_id, item_id)


@professor_courses_router.get("/items/{item_id}/work/{participant_id}")
def one_students_work(item_id: uuid.UUID, participant_id: uuid.UUID, auth: AuthContext = Depends(professor_only),
                      db: Session = Depends(get_db)):
    return gradebook.student_work(db, auth.user.user_id, item_id, participant_id)


@professor_courses_router.post("/items/{item_id}/work/{participant_id}/comments")
def answer_comment(item_id: uuid.UUID, participant_id: uuid.UUID, body: CommentIn,
                   auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    return gradebook.professor_comment(db, auth.user.user_id, item_id, participant_id, body.text)


@professor_courses_router.get("/items/{item_id}/files.zip", response_class=Response)
def all_files(item_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    data, name = gradebook.all_files_zip(db, auth.user.user_id, item_id)
    return send_file(data, "application/zip", name)


def _send(row) -> Response:
    path = lectures.file_path(row)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This file is no longer stored")
    return send_file(path.read_bytes(), row.media_type, row.file_name)


@professor_courses_router.get("/submission-files/{file_id}", response_class=Response)
def submitted_file(file_id: uuid.UUID, auth: AuthContext = Depends(professor_only), db: Session = Depends(get_db)):
    return _send(gradebook.open_file(db, file_id, professor_id=auth.user.user_id))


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


@student_courses_router.get("/items")
def my_items(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """Every exam and assignment of the student's courses, for the calendar. Never a draft."""
    return gradebook.my_items(db, auth.user.user_id)


@student_courses_router.get("/published")
def newly_published(auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return overview.student_published(db, auth.user.user_id)


@student_courses_router.get("/items/{item_id}")
def assignment_page(item_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    """The assignment with the student's own work, shown grade and comments. Right answers only after the due date
    and when the professor opened review."""
    return gradebook.student_item(db, auth.user.user_id, item_id)


@student_courses_router.get("/items/{item_id}/file", response_class=Response)
def student_item_file(item_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return _send(gradebook.item_file(db, item_id, student_id=auth.user.user_id))


@student_courses_router.post("/items/{item_id}/submission")
def hand_in(item_id: uuid.UUID, files: list[UploadFile] = File(), auth: AuthContext = Depends(student_only),
            db: Session = Depends(get_db)):
    """PDF, Word, PowerPoint or ZIP files, up to 10. Handing in again replaces them, until the due date."""
    return gradebook.hand_in_files(db, auth.user.user_id, item_id, files)


@student_courses_router.post("/items/{item_id}/answers")
def hand_in_answers(item_id: uuid.UUID, body: AnswersIn, auth: AuthContext = Depends(student_only),
                    db: Session = Depends(get_db)):
    """One answer (the index of the chosen option) per question. Cannot change afterwards."""
    return gradebook.hand_in_answers(db, auth.user.user_id, item_id, body.answers)


@student_courses_router.post("/items/{item_id}/comments")
def comment(item_id: uuid.UUID, body: CommentIn, auth: AuthContext = Depends(student_only),
            db: Session = Depends(get_db)):
    """Private between this student and the professors of the course."""
    return gradebook.student_comment(db, auth.user.user_id, item_id, body.text)


@student_courses_router.get("/submission-files/{file_id}", response_class=Response)
def my_submitted_file(file_id: uuid.UUID, auth: AuthContext = Depends(student_only), db: Session = Depends(get_db)):
    return _send(gradebook.open_file(db, file_id, student_id=auth.user.user_id))


# ---------- the bell ----------

@shared_router.get("/notifications")
def my_notifications(auth: AuthContext = Depends(professor_or_student), db: Session = Depends(get_db)):
    return notifications.mine(db, auth.user.user_id)


@shared_router.post("/notifications/read", status_code=NO_CONTENT)
def read_notifications(body: ReadIn, auth: AuthContext = Depends(professor_or_student),
                       db: Session = Depends(get_db)):
    notifications.mark_read(db, auth.user.user_id, body.ids)
