"""Demo course, taught by the demo professor, with the demo student enrolled."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import User
from app.education.models import Course, CourseAssignment, Enrollment

DEMO_COURSE = ("DEMO101", "Demo Course")


def seed_demo_course(db: Session) -> str:
    """Safe to run twice. Needs the demo users first."""
    code, title = DEMO_COURSE
    course = db.scalar(select(Course).where(Course.code == code))
    report = f"{'exists ' if course else 'created'}  COURSE     {code}"
    if course is None:
        course = Course(code=code, title=title)
        db.add(course)
        db.flush()
    professor = db.scalar(select(User).where(User.email == "professor@campus.test"))
    student = db.scalar(select(User).where(User.email == "student@campus.test"))
    if professor and db.get(CourseAssignment, (course.course_id, professor.user_id)) is None:
        db.add(CourseAssignment(course_id=course.course_id, professor_id=professor.user_id))
    if student and db.scalar(select(Enrollment).where(Enrollment.course_id == course.course_id,
                                                      Enrollment.student_id == student.user_id)) is None:
        db.add(Enrollment(course_id=course.course_id, student_id=student.user_id))
    db.commit()
    return report
