"""Exams, assignments, grades, handed-in work, comments and announcements of a course.

- An assignment can be saved as a draft. Students never get a draft, not even its title.
- Students hand in files (several), answer questions in Nexora, or hand in somewhere else.
- Grades are hidden until the professor shows them, one exam or assignment at a time. Changing a grade hides that
  column again.
- A student sees only their own grades, files, answers and comments, never a classmate's, not even the names.
- Files can change until the due date. Work can be handed in late (marked late) until the grades are shown.
- Right answers are never sent before the due date. The professor chooses when students can review their work.
"""
import io
import logging
import uuid
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import User
from app.core.service import audit, now
from app.education import lectures, notifications, participants, sheets, student
from app.education.lectures import Refused, file_path, my_course
from app.education.models import (Announcement, Course, CourseAssignment, Enrollment, Grade, GradeItem, HandIn,
                                  ItemAnswer, ItemComment, ItemKind, ItemQuestion, Participant, ReviewFrom,
                                  Submission, SubmissionFile)

logger = logging.getLogger(__name__)

# what students can hand in: PDF, Word, PowerPoint and ZIP
WORK_FORMATS = {**lectures.FORMATS, ".zip": ("application/zip", b"PK\x03\x04")}
MOST_FILES = 10


# ---------- views ----------

def _file_info(item: GradeItem) -> dict | None:
    return {"file_name": item.file_name, "size_bytes": item.size_bytes} if item.storage_uri else None


def item_view(item: GradeItem) -> dict:
    return {"item_id": str(item.item_id), "course_id": str(item.course_id), "kind": item.kind, "title": item.title,
            "instructions": item.instructions, "due_at": item.due_at, "max_score": float(item.max_score),
            "published_at": item.published_at, "shown_at": item.shown_at, "draft": item.shown_at is None,
            "hand_in": item.hand_in, "review_from": item.review_from, "file": _file_info(item)}


def question_view(q: ItemQuestion, with_answer: bool) -> dict:
    view = {"question_id": str(q.question_id), "position": q.position, "text": q.text, "options": q.options,
            "points": float(q.points)}
    return {**view, "correct": q.correct} if with_answer else view


def file_view(f: SubmissionFile) -> dict:
    return {"file_id": str(f.file_id), "file_name": f.file_name, "size_bytes": f.size_bytes, "added_at": f.added_at}


def submission_view(db: Session, s: Submission, due_at: datetime | None) -> dict:
    files = db.scalars(select(SubmissionFile).where(SubmissionFile.submission_id == s.submission_id)
                       .order_by(SubmissionFile.added_at, SubmissionFile.file_name))
    return {"submission_id": str(s.submission_id), "submitted_at": s.submitted_at,
            "late": due_at is not None and s.submitted_at > due_at, "files": [file_view(f) for f in files]}


def questions_of(db: Session, item_id: uuid.UUID) -> list[ItemQuestion]:
    return list(db.scalars(select(ItemQuestion).where(ItemQuestion.item_id == item_id)
                           .order_by(ItemQuestion.position)))


# ---------- professor: exams and assignments ----------

def my_item(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, lock: bool = False) -> GradeItem:
    item = db.get(GradeItem, item_id, with_for_update=lock)
    if item is None or db.get(CourseAssignment, (item.course_id, professor_id)) is None:
        raise Refused("Unknown exam or assignment", 404)
    return item


def items_of(db: Session, course_id: uuid.UUID, shown_only: bool = False) -> list[GradeItem]:
    where = [GradeItem.course_id == course_id] + ([GradeItem.shown_at.is_not(None)] if shown_only else [])
    return list(db.scalars(select(GradeItem).where(*where)
                           .order_by(GradeItem.due_at.nulls_last(), GradeItem.created_at)))


def _has_work(db: Session, item_id: uuid.UUID) -> bool:
    return db.scalar(select(func.count()).select_from(Submission).where(Submission.item_id == item_id)) > 0


def _set_questions(db: Session, item: GradeItem, questions: list[dict]) -> None:
    """Replaces the questions. The total is the sum of their points."""
    if not questions:
        raise Refused("Add at least one question", 422)
    for q in questions_of(db, item.item_id):
        db.delete(q)
    db.flush()
    total = Decimal(0)
    for position, q in enumerate(questions, 1):
        options = [o.strip() for o in q["options"]]
        if len(options) < 2 or any(not o for o in options):
            raise Refused(f"Question {position} needs at least two answers, none of them empty", 422)
        if not 0 <= q["correct"] < len(options):
            raise Refused(f"Question {position}: mark the right answer", 422)
        db.add(ItemQuestion(item_id=item.item_id, position=position, text=q["text"].strip(), options=options,
                            correct=q["correct"], points=q["points"]))
        total += Decimal(str(q["points"]))
    item.max_score = total


def add_item(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, values: dict) -> GradeItem:
    my_course(db, professor_id, course_id)
    questions, show = values.pop("questions", None), values.pop("show", True)
    if values["kind"] == ItemKind.EXAM.value:
        values["hand_in"] = HandIn.ELSEWHERE.value
    item = GradeItem(item_id=uuid.uuid4(), course_id=course_id, shown_at=now() if show else None, **values)
    db.add(item)
    db.flush()
    if item.hand_in == HandIn.QUESTIONS.value:
        _set_questions(db, item, questions or [])
    audit(db, "GRADE_ITEM_CREATED", professor_id, "grade_item", item.item_id, {"draft": not show})
    db.commit()
    return item


def change_item(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, values: dict) -> GradeItem:
    item = my_item(db, professor_id, item_id, lock=True)
    graded = db.scalar(select(func.count()).select_from(Grade).where(Grade.item_id == item_id)) > 0
    if "max_score" in values and Decimal(str(values["max_score"])) != item.max_score and graded:
        raise Refused("Some work is graded already, so the points cannot change")
    worked = _has_work(db, item_id)
    if "hand_in" in values and values["hand_in"] != item.hand_in and worked:
        raise Refused("Some students handed in already, so how they hand in cannot change")
    if "show" in values:
        show = values.pop("show")
        if not show and item.shown_at and worked:
            raise Refused("Some students handed in already, so this cannot become a draft again")
        item.shown_at = (item.shown_at or now()) if show else None
    questions = values.pop("questions", None)
    for name, value in values.items():
        setattr(item, name, value)
    if item.kind == ItemKind.EXAM.value:
        item.hand_in = HandIn.ELSEWHERE.value
    if item.hand_in == HandIn.QUESTIONS.value and (questions is not None or not questions_of(db, item_id)):
        if worked:
            raise Refused("Some students answered already, so the questions cannot change")
        if graded:
            raise Refused("Some work is graded already, so the questions cannot change")
        _set_questions(db, item, questions or [])
    audit(db, "GRADE_ITEM_CHANGED", professor_id, "grade_item", item_id)
    db.commit()
    return item


def delete_item(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, with_grades: bool) -> None:
    item = my_item(db, professor_id, item_id, lock=True)
    files = _files_of(db, [item_id])
    work = db.scalar(select(func.count()).select_from(Submission).where(Submission.item_id == item_id))
    grades = db.scalar(select(func.count()).select_from(Grade).where(Grade.item_id == item_id))
    if (work or grades) and not with_grades:
        raise Refused(f"This has {grades} grades and {work} hand-ins from students")
    audit(db, "GRADE_ITEM_DELETED", professor_id, "grade_item", item_id, {"grades": grades, "hand_ins": work})
    own = item.storage_uri
    db.delete(item)
    db.commit()
    for uri in [f.storage_uri for f in files] + ([own] if own else []):
        delete_stored(uri)


def _files_of(db: Session, item_ids: list[uuid.UUID]) -> list[SubmissionFile]:
    return list(db.scalars(select(SubmissionFile).join(Submission).where(Submission.item_id.in_(item_ids))))


def delete_stored(storage_uri: str) -> None:
    try:
        file_path(SubmissionFile(storage_uri=storage_uri)).unlink(missing_ok=True)
    except OSError as error:  # nobody can reach it any more; somebody has to clean it up by hand
        logger.error("A deleted file is still on disk: %s", type(error).__name__)


def attach_file(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, file: UploadFile | None) -> GradeItem:
    """The professor's own file for an assignment (instructions, a template). None removes it."""
    item = my_item(db, professor_id, item_id, lock=True)
    old = item.storage_uri
    if file is None:
        item.file_name = item.media_type = item.size_bytes = item.storage_uri = None
    else:
        stored = lectures.store(file, None, professor_id)
        item.file_name, item.media_type = stored.file_name, stored.media_type
        item.size_bytes, item.storage_uri = stored.size_bytes, stored.storage_uri
    try:
        db.commit()
    except Exception:
        if file is not None:
            delete_stored(item.storage_uri)
        raise
    if old:
        delete_stored(old)
    return item


# ---------- professor: grades ----------

def _last_opened(db: Session, course_id: uuid.UUID) -> dict[uuid.UUID, datetime | None]:
    return dict(db.execute(select(Enrollment.student_id, Enrollment.last_opened_at)
                           .where(Enrollment.course_id == course_id)).all())


def gradebook(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID) -> dict:
    people = participants.all_of(db, professor_id, course_id)
    opened(db, professor_id, course_id)
    items = items_of(db, course_id)
    ids = [i.item_id for i in items]
    grades: dict[uuid.UUID, dict] = {}
    for g in db.scalars(select(Grade).where(Grade.item_id.in_(ids))):
        grades.setdefault(g.participant_id, {})[str(g.item_id)] = {"score": float(g.score), "feedback": g.feedback}
    handed_in: dict[uuid.UUID, dict] = {}
    due = {i.item_id: i.due_at for i in items}
    for s in db.scalars(select(Submission).where(Submission.item_id.in_(ids))):
        handed_in.setdefault(s.student_id, {})[str(s.item_id)] = submission_view(db, s, due[s.item_id])
    last = _last_opened(db, course_id)
    return {"items": [item_view(i) for i in items],
            "participants": [{**participants.view(p), "grades": grades.get(p.participant_id, {}),
                              "submissions": handed_in.get(p.student_id, {}),
                              "last_opened_at": last.get(p.student_id)} for p in people]}


def opened(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID) -> None:
    """For "the courses opened most recently" on the dashboard."""
    link = db.get(CourseAssignment, (course_id, professor_id))
    if link is not None:
        link.last_opened_at = now()
        db.commit()


def _score(value, best: Decimal) -> Decimal:
    """Raises ValueError with a text for the professor."""
    text = str(value).strip()
    if text.count(",") == 1 and "." not in text:
        text = text.replace(",", ".")  # 8,5
    try:
        score = Decimal(text)
    except InvalidOperation:
        raise ValueError(f'"{text[:20]}" is not a number') from None
    if not score.is_finite() or score < 0 or score > best:
        raise ValueError(f"The grade must be from 0 to {best.normalize():f}")
    return round(score, 2)


def _save(db: Session, item: GradeItem, participant_id: uuid.UUID, score: Decimal | None,
          feedback: str | None) -> bool:
    """Returns True when the grade changed."""
    grade = db.get(Grade, (item.item_id, participant_id))
    if score is None:
        if grade:
            db.delete(grade)
            return True
        return False
    if grade is None:
        db.add(Grade(item_id=item.item_id, participant_id=participant_id, score=score, feedback=feedback or ""))
        return True
    changed = grade.score != score or (feedback is not None and feedback != grade.feedback)
    grade.score, grade.updated_at = score, now()
    if feedback is not None:  # a file without a feedback column keeps the old feedback
        grade.feedback = feedback
    return changed


def _hide_if_changed(item: GradeItem, changed: bool) -> None:
    """A changed grade is hidden again until the professor shows the grades again."""
    if changed and item.published_at is not None:
        item.published_at = None


def save_grades(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, entries: list) -> None:
    """All or nothing. An entry without a score removes the grade."""
    item = my_item(db, professor_id, item_id, lock=True)
    people = {p.participant_id: p for p in participants.active(db, item.course_id)}
    changed = False
    for entry in entries:
        if entry.participant_id not in people:
            raise Refused("Unknown student", 404)
        try:
            score = None if entry.score is None else _score(entry.score, item.max_score)
        except ValueError as problem:
            raise Refused(f"{people[entry.participant_id].name}: {problem}", 422) from None
        changed |= _save(db, item, entry.participant_id, score, entry.feedback)
    _hide_if_changed(item, changed)
    audit(db, "GRADES_SAVED", professor_id, "grade_item", item_id, {"count": len(entries)})
    db.commit()


def import_grades(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, file: UploadFile) -> dict:
    """Saves the good rows and says what is wrong with the others. An empty grade changes nothing."""
    item = my_item(db, professor_id, item_id, lock=True)
    rows = sheets.read(file, item.title)
    if not any(r.cells.get("grade") for r in rows):
        raise Refused(f'The list needs a column named "Grade" or "{item.title}"', 422)
    if not any(r.cells.get("number") or r.cells.get("email") for r in rows):
        raise Refused("The list needs a column for the student ID or the email", 422)
    people = participants.active(db, item.course_id)
    by_number = {p.student_number.lower(): p for p in people}
    by_email = {p.email: p for p in people}
    saved, empty, errors, seen, changed = 0, 0, [], set(), False
    for row in rows:
        number, email = row.cells.get("number", ""), row.cells.get("email", "").lower()
        p = by_number.get(number.lower()) if number else by_email.get(email)
        value, problem = row.cells.get("grade", ""), None
        if value in ("", "-"):
            empty += 1
            continue
        if p is None:
            problem = "This student is not in the course"
        elif email and number and p.email != email:
            problem = "The student ID and the email belong to different students"
        elif p.participant_id in seen:
            problem = "This student is in the list twice"
        else:
            try:
                score = _score(value, item.max_score)
            except ValueError as wrong:
                problem = str(wrong)
        if problem:
            errors.append({"line": row.line, "student": number or email or row.cells.get("name", ""),
                           "problem": problem})
            continue
        seen.add(p.participant_id)
        changed |= _save(db, item, p.participant_id, score, row.cells.get("feedback"))
        saved += 1
    _hide_if_changed(item, changed)
    audit(db, "GRADES_SAVED", professor_id, "grade_item", item_id, {"count": saved, "refused": len(errors)})
    db.commit()
    return {"saved": saved, "empty": empty, "errors": errors}


def publish(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, visible: bool) -> GradeItem:
    item = my_item(db, professor_id, item_id, lock=True)
    if visible and item.shown_at is None:
        raise Refused("Show the assignment to students first")
    if visible and not db.scalar(select(func.count()).select_from(Grade).where(Grade.item_id == item_id)):
        raise Refused("There are no grades to publish yet")
    item.published_at = (item.published_at or now()) if visible else None
    audit(db, "GRADES_PUBLISHED" if visible else "GRADES_HIDDEN", professor_id, "grade_item", item_id)
    db.commit()
    return item


# ---------- professor: handed-in work ----------

def work(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID) -> dict:
    """Every student of the course: what they handed in, when, and the grade (hidden or shown)."""
    item = my_item(db, professor_id, item_id)
    people = participants.all_of(db, professor_id, item.course_id)
    by_student = {s.student_id: s for s in db.scalars(select(Submission).where(Submission.item_id == item_id))}
    grades = {g.participant_id: g for g in db.scalars(select(Grade).where(Grade.item_id == item_id))}
    rows = []
    for p in people:
        s, g = by_student.get(p.student_id), grades.get(p.participant_id)
        rows.append({**participants.view(p), "submission": submission_view(db, s, item.due_at) if s else None,
                     "grade": {"score": float(g.score), "feedback": g.feedback} if g else None})
    return {"item": item_view(item), "course": _course_name(db, item.course_id), "students": rows}


def _course_name(db: Session, course_id: uuid.UUID) -> dict:
    course = db.get(Course, course_id)
    return {"course_id": str(course.course_id), "code": course.code, "title": course.title}


def student_work(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, participant_id: uuid.UUID) -> dict:
    """One student's work, with the answers and right answers (for the professor), the grade and the comments."""
    item = my_item(db, professor_id, item_id)
    p = participants.mine(db, professor_id, participant_id)
    if p.course_id != item.course_id:
        raise Refused("Unknown student", 404)
    s = db.scalar(select(Submission).where(Submission.item_id == item_id, Submission.student_id == p.student_id)) \
        if p.student_id else None
    g = db.get(Grade, (item_id, participant_id))
    return {"item": item_view(item), "course": _course_name(db, item.course_id), "student": participants.view(p),
            "submission": submission_view(db, s, item.due_at) if s else None,
            "questions": [question_view(q, True) for q in questions_of(db, item_id)],
            "answers": _answers(db, s) if s else {},
            "grade": {"score": float(g.score), "feedback": g.feedback} if g else None,
            "comments": comments(db, item_id, p.student_id) if p.student_id else []}


def _answers(db: Session, s: Submission) -> dict[str, int]:
    return {str(a.question_id): a.chosen for a in db.scalars(select(ItemAnswer)
                                                             .where(ItemAnswer.submission_id == s.submission_id))}


def all_files_zip(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID) -> tuple[bytes, str]:
    """"Download all files": one folder per student, named with the student ID."""
    item = my_item(db, professor_id, item_id)
    numbers = {p.student_id: p.student_number for p in participants.active(db, item.course_id) if p.student_id}
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for s in db.scalars(select(Submission).where(Submission.item_id == item_id)):
            folder = numbers.get(s.student_id, str(s.student_id))
            for f in db.scalars(select(SubmissionFile).where(SubmissionFile.submission_id == s.submission_id)):
                path = file_path(f)
                if path.is_file():
                    archive.write(path, f"{folder}/{Path(f.file_name).name}")
    return data.getvalue(), f"{item.title[:80]}.zip"


def open_file(db: Session, file_id: uuid.UUID, *, professor_id: uuid.UUID | None = None,
              student_id: uuid.UUID | None = None) -> SubmissionFile:
    """For the professors of the course, or for the student who handed it in. Also with the file's link."""
    row = db.execute(select(SubmissionFile, Submission).join(Submission)
                     .where(SubmissionFile.file_id == file_id)).first()
    if row is None or (student_id is not None and row[1].student_id != student_id):
        raise Refused("Unknown file", 404)
    if student_id is None:
        my_item(db, professor_id, row[1].item_id)
    return row[0]


def item_file(db: Session, item_id: uuid.UUID, *, professor_id: uuid.UUID | None = None,
              student_id: uuid.UUID | None = None) -> GradeItem:
    """The professor's file of an assignment: for its professors, and for its students once it is shown."""
    if professor_id is not None:
        item = my_item(db, professor_id, item_id)
    else:
        item = _shown_item(db, student_id, item_id)
    if not item.storage_uri:
        raise Refused("This assignment has no file", 404)
    return item


# ---------- comments: between one student and the professors of the course ----------

def comments(db: Session, item_id: uuid.UUID, student_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(ItemComment, User.name, User.role).join(User, User.user_id == ItemComment.author_id)
                      .where(ItemComment.item_id == item_id, ItemComment.student_id == student_id)
                      .order_by(ItemComment.created_at))
    return [{"comment_id": str(c.comment_id), "text": c.text, "created_at": c.created_at, "author": name,
             "from_professor": role == "PROFESSOR"} for c, name, role in rows]


def add_comment(db: Session, author_id: uuid.UUID, item: GradeItem, student_id: uuid.UUID, text: str) -> list[dict]:
    db.add(ItemComment(item_id=item.item_id, student_id=student_id, author_id=author_id, text=text))
    db.commit()
    return comments(db, item.item_id, student_id)


def professor_comment(db: Session, professor_id: uuid.UUID, item_id: uuid.UUID, participant_id: uuid.UUID,
                      text: str) -> list[dict]:
    item = my_item(db, professor_id, item_id)
    p = participants.mine(db, professor_id, participant_id)
    if p.course_id != item.course_id or p.student_id is None:
        raise Refused("Unknown student", 404)
    return add_comment(db, professor_id, item, p.student_id, text)


# ---------- announcements ----------

def announcements(db: Session, course_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(Announcement, User.name).join(User, User.user_id == Announcement.posted_by)
                      .where(Announcement.course_id == course_id).order_by(Announcement.posted_at.desc()))
    return [{"announcement_id": str(a.announcement_id), "title": a.title, "text": a.text, "posted_at": a.posted_at,
             "posted_by": name} for a, name in rows]


def announce(db: Session, professor_id: uuid.UUID, course_id: uuid.UUID, title: str, text: str) -> None:
    """Every student enrolled in this course gets it in the bell, and nobody else."""
    course = my_course(db, professor_id, course_id)
    db.add(Announcement(course_id=course_id, posted_by=professor_id, title=title, text=text))
    notifications.add(db, notifications.students_of(db, course_id), "ANNOUNCEMENT", f"{course.title}: {title}",
                      {"course_id": str(course_id), "tab": "announcements"})
    audit(db, "ANNOUNCEMENT_POSTED", professor_id, "course", course_id)
    db.commit()


def delete_announcement(db: Session, professor_id: uuid.UUID, announcement_id: uuid.UUID) -> None:
    announcement = db.get(Announcement, announcement_id)
    if announcement is None:
        raise Refused("Unknown announcement", 404)
    my_course(db, professor_id, announcement.course_id)
    db.delete(announcement)
    db.commit()


# ---------- student ----------

def _shown_item(db: Session, student_id: uuid.UUID, item_id: uuid.UUID, lock: bool = False) -> GradeItem:
    item = db.get(GradeItem, item_id, with_for_update=lock)
    if item is None or item.shown_at is None or not student.enrolled(db, student_id, item.course_id):
        raise Refused("Unknown assignment", 404)
    return item


def _my_grades(db: Session, student_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, Grade]:
    """Only grades the professor has shown."""
    return {g.item_id: g for g in db.scalars(
        select(Grade).join(Participant, Participant.participant_id == Grade.participant_id)
        .join(GradeItem, GradeItem.item_id == Grade.item_id)
        .where(Grade.item_id.in_(ids), Participant.student_id == student_id, Participant.removed_at.is_(None),
               GradeItem.published_at.is_not(None)))}


def _graded(db: Session, student_id: uuid.UUID, item_id: uuid.UUID) -> bool:
    """Whether the work has a grade, shown or not. Only the fact is used, never the hidden grade."""
    return db.scalar(select(func.count()).select_from(Grade)
                     .join(Participant, Participant.participant_id == Grade.participant_id)
                     .where(Grade.item_id == item_id, Participant.student_id == student_id)) > 0


def _for_student(db: Session, student_id: uuid.UUID, items: list[GradeItem]) -> list[dict]:
    ids = [i.item_id for i in items]
    work_of = {s.item_id: s for s in db.scalars(select(Submission).where(Submission.item_id.in_(ids),
                                                                         Submission.student_id == student_id))}
    grades = _my_grades(db, student_id, ids)
    result = []
    for item in items:
        s, grade = work_of.get(item.item_id), grades.get(item.item_id)
        view = {k: v for k, v in item_view(item).items() if k not in ("draft", "shown_at")}
        result.append({**view, "submission": submission_view(db, s, item.due_at) if s else None,
                       "grade": {"score": float(grade.score), "feedback": grade.feedback} if grade else None,
                       "graded": grade is not None or _graded(db, student_id, item.item_id)})
    return result


def student_course(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> dict:
    """Announcements, and the exams and assignments shown to students with the student's own work and shown grades.
    No list of classmates."""
    enrollment = db.scalar(select(Enrollment).where(Enrollment.student_id == student_id,
                                                    Enrollment.course_id == course_id))
    if enrollment is None or not student.enrolled(db, student_id, course_id):
        raise Refused("Unknown course", 404)
    enrollment.last_opened_at = now()
    db.commit()
    professors = db.scalars(select(User.name).join(CourseAssignment, CourseAssignment.professor_id == User.user_id)
                            .where(CourseAssignment.course_id == course_id).order_by(User.name))
    return {"professors": list(professors), "announcements": announcements(db, course_id),
            "items": _for_student(db, student_id, items_of(db, course_id, shown_only=True))}


def my_items(db: Session, student_id: uuid.UUID) -> list[dict]:
    """Every exam and assignment of the student's courses, for the calendar. Never a draft."""
    courses: dict[uuid.UUID, Course] = {c.course_id: c for c in student.my_courses(db, student_id)}
    items = list(db.scalars(select(GradeItem).where(GradeItem.course_id.in_(courses), GradeItem.shown_at.is_not(None))
                            .order_by(GradeItem.due_at.nulls_last(), GradeItem.created_at)))
    return [{**i, "course_code": courses[uuid.UUID(i["course_id"])].code,
             "course_title": courses[uuid.UUID(i["course_id"])].title} for i in _for_student(db, student_id, items)]


def deadlines(db: Session, student_id: uuid.UUID) -> list[dict]:
    """The next exams and assignments of all courses, the nearest first. Never a draft."""
    courses: dict[uuid.UUID, Course] = {c.course_id: c for c in student.my_courses(db, student_id)}
    items = list(db.scalars(select(GradeItem).where(GradeItem.course_id.in_(courses), GradeItem.due_at >= now(),
                                                    GradeItem.shown_at.is_not(None))
                            .order_by(GradeItem.due_at).limit(10)))
    return [{**i, "course_code": courses[uuid.UUID(i["course_id"])].code,
             "course_title": courses[uuid.UUID(i["course_id"])].title} for i in _for_student(db, student_id, items)]


def review_open(db: Session, student_id: uuid.UUID, item: GradeItem, s: Submission | None) -> bool:
    if s is None:
        return False
    if item.review_from == ReviewFrom.HANDED_IN.value:
        return True
    if item.review_from == ReviewFrom.GRADED.value:
        return _graded(db, student_id, item.item_id)
    return item.published_at is not None


def due_passed(item: GradeItem) -> bool:
    return item.due_at is not None and now() > item.due_at


def student_item(db: Session, student_id: uuid.UUID, item_id: uuid.UUID) -> dict:
    """The assignment page: instructions, the student's own work, the shown grade, and the comments.
    Questions come without the right answers; the student's answers come back once review is open, the right
    answers only when review is open AND the due date has passed."""
    item = _shown_item(db, student_id, item_id)
    s = db.scalar(select(Submission).where(Submission.item_id == item_id, Submission.student_id == student_id))
    grade = _my_grades(db, student_id, [item_id]).get(item_id)
    can_review = review_open(db, student_id, item, s)
    show_right = can_review and due_passed(item)
    questions = questions_of(db, item_id) if item.hand_in == HandIn.QUESTIONS.value else []
    view = {k: v for k, v in item_view(item).items() if k not in ("draft", "shown_at")}
    return {**view, "course": _course_name(db, item.course_id),
            "questions": [question_view(q, show_right) for q in questions],
            "submission": submission_view(db, s, item.due_at) if s else None,
            "answers": _answers(db, s) if s and can_review else {},
            "review_open": can_review, "right_answers_shown": show_right,
            "grade": {"score": float(grade.score), "feedback": grade.feedback} if grade else None,
            "graded": grade is not None or _graded(db, student_id, item_id),
            "comments": comments(db, item_id, student_id)}


def _check_can_hand_in(item: GradeItem, s: Submission | None) -> None:
    if item.kind != ItemKind.ASSIGNMENT.value:
        raise Refused("Unknown assignment", 404)
    if item.published_at:
        raise Refused("The grades are out, so this assignment is closed")
    if s is not None and due_passed(item):
        raise Refused("The due date has passed, so your work cannot change")


def _count_hand_ins(db: Session, item: GradeItem) -> None:
    count = db.scalar(select(func.count()).select_from(Submission).where(Submission.item_id == item.item_id))
    notifications.handed_in(db, item.course_id, item.item_id, item.title, count)


def hand_in_files(db: Session, student_id: uuid.UUID, item_id: uuid.UUID, files: list[UploadFile]) -> dict:
    """Replaces the files handed in with these (PDF, Word, PowerPoint or ZIP)."""
    item = _shown_item(db, student_id, item_id, lock=True)
    if item.hand_in != HandIn.FILE.value:
        raise Refused("This assignment is not handed in as a file here")
    if not 1 <= len(files) <= MOST_FILES:
        raise Refused(f"Hand in 1 to {MOST_FILES} files", 422)
    s = db.scalar(select(Submission).where(Submission.item_id == item_id, Submission.student_id == student_id))
    _check_can_hand_in(item, s)
    stored = []
    try:
        for file in files:
            stored.append(lectures.store(file, None, None, WORK_FORMATS))
    except BaseException:
        for f in stored:
            delete_stored(f.storage_uri)
        raise
    old = [f.storage_uri for f in db.scalars(select(SubmissionFile).where(
        SubmissionFile.submission_id == s.submission_id))] if s else []
    first = s is None
    if s is None:
        s = Submission(submission_id=uuid.uuid4(), item_id=item_id, student_id=student_id)
        db.add(s)
        db.flush()
    else:
        for f in db.scalars(select(SubmissionFile).where(SubmissionFile.submission_id == s.submission_id)):
            db.delete(f)
    for f in stored:
        db.add(SubmissionFile(submission_id=s.submission_id, file_name=f.file_name, media_type=f.media_type,
                              size_bytes=f.size_bytes, storage_uri=f.storage_uri))
    s.submitted_at = now()
    if first:
        db.flush()
        _count_hand_ins(db, item)
    try:
        db.commit()
    except Exception:
        for f in stored:
            delete_stored(f.storage_uri)
        raise
    for uri in old:
        delete_stored(uri)
    return submission_view(db, s, item.due_at)


def hand_in_answers(db: Session, student_id: uuid.UUID, item_id: uuid.UUID, chosen: dict[uuid.UUID, int]) -> dict:
    """One answer for every question. Answers cannot change after handing in. Nexora marks them at once; the grade
    stays hidden until the professor shows the grades."""
    item = _shown_item(db, student_id, item_id, lock=True)
    if item.hand_in != HandIn.QUESTIONS.value:
        raise Refused("This assignment has no questions to answer here")
    s = db.scalar(select(Submission).where(Submission.item_id == item_id, Submission.student_id == student_id))
    if s is not None:
        raise Refused("You handed this in already, so the answers cannot change")
    _check_can_hand_in(item, None)
    questions = questions_of(db, item_id)
    if set(chosen) != {q.question_id for q in questions}:
        raise Refused("Answer every question before you hand in", 422)
    for q in questions:
        if not 0 <= chosen[q.question_id] < len(q.options):
            raise Refused(f"Question {q.position}: choose one of the answers", 422)
    s = Submission(submission_id=uuid.uuid4(), item_id=item_id, student_id=student_id)
    db.add(s)
    db.flush()
    score = Decimal(0)
    for q in questions:
        db.add(ItemAnswer(submission_id=s.submission_id, question_id=q.question_id, chosen=chosen[q.question_id]))
        if chosen[q.question_id] == q.correct:
            score += q.points
    participants._add_enrolled(db, item.course_id)  # an enrolled student always has a line in the gradebook
    db.flush()
    participant = db.scalar(select(Participant).where(Participant.course_id == item.course_id,
                                                      Participant.student_id == student_id,
                                                      Participant.removed_at.is_(None)))
    if participant is not None:
        _save(db, item, participant.participant_id, score, None)
    db.flush()
    _count_hand_ins(db, item)
    db.commit()
    return submission_view(db, s, item.due_at)


def student_comment(db: Session, student_id: uuid.UUID, item_id: uuid.UUID, text: str) -> list[dict]:
    item = _shown_item(db, student_id, item_id)
    return add_comment(db, student_id, item, student_id, text)
