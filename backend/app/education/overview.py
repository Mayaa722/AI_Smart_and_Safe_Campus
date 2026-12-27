"""What the dashboards and calendars need, in one call each.

Professor: drafts waiting for review, courses with their numbers (opened most recently first), work to grade, and
every exam and assignment of their courses (drafts too) for the calendar.
Student: texts published in their courses, newest first, with the professor who approved each.
"""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import User
from app.education import participants, student
from app.education.gradebook import item_view
from app.education.models import (ContentStatus as C, ContentType, Course, CourseAssignment, Enrollment,
                                  GeneratedEducationalContent as Content, Grade, GradeItem, Lecture, Participant,
                                  Submission)
from app.education.router import course_view


def _my_courses(db: Session, professor_id: uuid.UUID) -> list[tuple[Course, object]]:
    return list(db.execute(select(Course, CourseAssignment.last_opened_at).join(CourseAssignment)
                           .where(CourseAssignment.professor_id == professor_id)
                           .order_by(CourseAssignment.last_opened_at.desc().nulls_last(), Course.code)).all())


def _counts(db: Session, course_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    counts = {c: {"lectures": 0, "with_summary": 0, "students": 0} for c in course_ids}
    for course_id, n in db.execute(select(Lecture.course_id, func.count()).where(
            Lecture.course_id.in_(course_ids), Lecture.hidden_at.is_(None)).group_by(Lecture.course_id)):
        counts[course_id]["lectures"] = n
    for course_id, n in db.execute(
            select(Lecture.course_id, func.count(func.distinct(Lecture.lecture_id))).join(Content)
            .where(Lecture.course_id.in_(course_ids), Lecture.hidden_at.is_(None),
                   Content.content_type == ContentType.SUMMARY.value, Content.status == C.PUBLISHED.value)
            .group_by(Lecture.course_id)):
        counts[course_id]["with_summary"] = n
    for course_id, n in db.execute(select(Participant.course_id, func.count()).where(
            Participant.course_id.in_(course_ids), Participant.removed_at.is_(None)).group_by(Participant.course_id)):
        counts[course_id]["students"] = n
    return counts


def _item_counts(db: Session, items: list[GradeItem]) -> dict[uuid.UUID, dict]:
    """handed_in, graded, and to_grade (handed in without a grade yet)."""
    result = {i.item_id: {"handed_in": 0, "graded": 0, "to_grade": 0} for i in items}
    ids = list(result)
    for item_id, n in db.execute(select(Submission.item_id, func.count()).where(Submission.item_id.in_(ids))
                                 .group_by(Submission.item_id)):
        result[item_id]["handed_in"] = n
    for item_id, n in db.execute(select(Grade.item_id, func.count()).where(Grade.item_id.in_(ids))
                                 .group_by(Grade.item_id)):
        result[item_id]["graded"] = n
    graded = select(Grade.item_id, Participant.student_id).join(Participant)
    rows = db.execute(select(Submission.item_id, Submission.student_id).where(Submission.item_id.in_(ids))).all()
    have = set(db.execute(graded.where(Grade.item_id.in_(ids))).all())
    for item_id, student_id in rows:
        if (item_id, student_id) not in have:
            result[item_id]["to_grade"] += 1
    return result


def professor_items(db: Session, professor_id: uuid.UUID) -> list[dict]:
    courses = {c.course_id: c for c, _ in _my_courses(db, professor_id)}
    items = list(db.scalars(select(GradeItem).where(GradeItem.course_id.in_(courses))
                            .order_by(GradeItem.due_at.nulls_last(), GradeItem.created_at)))
    counts = _item_counts(db, items)
    students = _counts(db, list(courses))
    return [{**item_view(i), **counts[i.item_id], "students": students[i.course_id]["students"],
             "course_code": courses[i.course_id].code, "course_title": courses[i.course_id].title} for i in items]


def professor_overview(db: Session, professor_id: uuid.UUID) -> dict:
    rows = _my_courses(db, professor_id)
    ids = [c.course_id for c, _ in rows]
    for course_id in ids:  # enrolled students get their line, as when the gradebook opens
        participants._add_enrolled(db, course_id)
    db.commit()
    counts = _counts(db, ids)
    drafts = db.execute(select(Content, Lecture, Course).join(Lecture, Lecture.lecture_id == Content.lecture_id)
                        .join(Course, Course.course_id == Lecture.course_id)
                        .where(Lecture.course_id.in_(ids), Content.status.in_([C.VALIDATED.value, C.APPROVED.value]))
                        .order_by(Content.created_at.desc())).all()
    items = professor_items(db, professor_id)
    return {
        "courses": [{**course_view(c), **counts[c.course_id], "last_opened_at": opened} for c, opened in rows],
        "drafts": [{"content_id": str(content.content_id), "content_type": content.content_type,
                    "status": content.status, "title": content.body.get("title"),
                    "warnings": len(content.body.get("warnings", [])) + len(content.body.get("uncertainties", [])),
                    "lecture_id": str(lecture.lecture_id), "lecture": lecture.title, "sequence": lecture.sequence,
                    "course_id": str(course.course_id), "course": course.title, "created_at": content.created_at,
                    "review_note": content.review_note}
                   for content, lecture, course in drafts],
        "to_grade": [i for i in items if i["to_grade"]],
    }


def approver_names(db: Session, contents: list[Content]) -> dict[uuid.UUID, str]:
    ids = {c.reviewed_by for c in contents if c.reviewed_by}
    return dict(db.execute(select(User.user_id, User.name).where(User.user_id.in_(ids))).all()) if ids else {}


def student_published(db: Session, student_id: uuid.UUID, limit: int = 10) -> list[dict]:
    courses = {c.course_id: c for c in student.my_courses(db, student_id)}
    rows = db.execute(select(Content, Lecture).join(Lecture, Lecture.lecture_id == Content.lecture_id)
                      .where(Lecture.course_id.in_(courses), Lecture.hidden_at.is_(None),
                             Content.status == C.PUBLISHED.value)
                      .order_by(Content.published_at.desc()).limit(limit)).all()
    names = approver_names(db, [c for c, _ in rows])
    return [{"content_id": str(c.content_id), "content_type": c.content_type, "title": c.body.get("title"),
             "lecture_id": str(lecture.lecture_id), "lecture": lecture.title,
             "course_id": str(lecture.course_id), "course": courses[lecture.course_id].title,
             "published_at": c.published_at, "approved_by": names.get(c.reviewed_by)} for c, lecture in rows]


def published_with_approver(db: Session, contents: list[Content]) -> list[dict]:
    names = approver_names(db, contents)
    return [{**student.published_view(c), "approved_by": names.get(c.reviewed_by)} for c in contents]



def student_courses(db: Session, student_id: uuid.UUID) -> list[dict]:
    """The student's courses with their professors, how many lectures they can open, and when the student last
    opened each course."""
    courses = student.my_courses(db, student_id)
    ids = [c.course_id for c in courses]
    opened = dict(db.execute(select(Enrollment.course_id, Enrollment.last_opened_at)
                             .where(Enrollment.student_id == student_id, Enrollment.course_id.in_(ids))).all())
    teachers: dict[uuid.UUID, list[str]] = {}
    for course_id, name in db.execute(select(CourseAssignment.course_id, User.name)
                                      .join(User, User.user_id == CourseAssignment.professor_id)
                                      .where(CourseAssignment.course_id.in_(ids)).order_by(User.name)):
        teachers.setdefault(course_id, []).append(name)
    return [{**course_view(c), "professors": teachers.get(c.course_id, []),
             "lectures": len(student.lectures(db, student_id, c.course_id)),
             "last_opened_at": opened.get(c.course_id)} for c in courses]
