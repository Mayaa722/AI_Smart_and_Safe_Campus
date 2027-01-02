"""Demo course, taught by the demo professor, with the demo student enrolled, and a little demo work."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import Student, User
from app.education.models import (Course, CourseAssignment, Enrollment, Grade, GradeItem, ItemAnswer, ItemQuestion,
                                  Participant, Submission)
from app.core.service import now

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


# Fake students for the demo (Maya, 2027-01-02). They have no accounts: they are lines of the student list only.
DEMO_STUDENTS = [("D2001", "Salma Adel", "salma.adel@demo.campus.test"),
                 ("D2002", "Omar Hany", "omar.hany@demo.campus.test"),
                 ("D2003", "Nour Samir", "nour.samir@demo.campus.test"),
                 ("D2004", "Youssef Tarek", "youssef.tarek@demo.campus.test")]
# (title, kind, hand_in, days from today to the due date, max score, shown, grades shown, grade of each line)
DEMO_ITEMS = [
    ("Assignment 1: Activation functions", "ASSIGNMENT", "QUESTIONS", -10, 10, True, True, [8, 9, 6, 10, 7]),
    ("Midterm exam", "EXAM", "ELSEWHERE", -3, 20, True, False, [15, 17, 12, 19, 14]),
    ("Assignment 2: CNN layers", "ASSIGNMENT", "FILE", 7, 10, True, False, None),
    ("Assignment 3: Regularization", "ASSIGNMENT", "FILE", 14, 10, False, False, None),  # a draft
]


def seed_demo_work(db: Session) -> str:
    """Fake students, work handed in and graded, and one draft in the demo course. Safe to run twice: nothing is
    changed or deleted, only what is missing is added. Needs seed_demo_course first."""
    course = db.scalar(select(Course).where(Course.code == DEMO_COURSE[0]))
    if course is None:
        return "skipped  DEMO WORK  (no demo course)"
    today = now()
    lines = []
    student = db.scalar(select(Student).join(User, User.user_id == Student.user_id)
                        .where(User.email == "student@campus.test"))
    if student is not None:
        lines.append((student.student_id, student.user.name, student.user.email, student.user_id))
    lines += [(number, name, email, None) for number, name, email in DEMO_STUDENTS]
    people = []
    for number, name, email, user_id in lines:
        line = db.scalar(select(Participant).where(Participant.course_id == course.course_id,
                                                   (Participant.student_number == number) | (Participant.email == email)))
        if line is None:
            line = Participant(course_id=course.course_id, student_id=user_id, student_number=number, name=name,
                               email=email)
            db.add(line)
            db.flush()
        people.append(line)
    added = 0
    for title, kind, hand_in, days, best, shown, grades_shown, scores in DEMO_ITEMS:
        if db.scalar(select(GradeItem).where(GradeItem.course_id == course.course_id, GradeItem.title == title)):
            continue
        added += 1
        item = GradeItem(course_id=course.course_id, kind=kind, title=title, hand_in=hand_in, max_score=Decimal(best),
                         due_at=today + timedelta(days=days), shown_at=today - timedelta(days=20) if shown else None,
                         published_at=today - timedelta(days=2) if grades_shown else None,
                         instructions="Demo work. Nothing here is real.")
        db.add(item)
        db.flush()
        if hand_in == "QUESTIONS":
            questions = [ItemQuestion(item_id=item.item_id, position=1, text="Which activation is the default for "
                                      "hidden layers?", options=["Sigmoid", "ReLU", "Softmax"], correct=1,
                                      points=Decimal(5)),
                         ItemQuestion(item_id=item.item_id, position=2, text="What does softmax give?",
                                      options=["Probabilities that add up to 1", "Only 0 or 1", "Negative numbers"],
                                      correct=0, points=Decimal(5))]
            db.add_all(questions)
            db.flush()
            if student is not None:  # the demo student handed it in
                work = Submission(item_id=item.item_id, student_id=student.user_id,
                                  submitted_at=item.due_at - timedelta(days=1))
                db.add(work)
                db.flush()
                db.add_all([ItemAnswer(submission_id=work.submission_id, question_id=questions[0].question_id, chosen=1),
                            ItemAnswer(submission_id=work.submission_id, question_id=questions[1].question_id, chosen=2)])
        for line, score in zip(people, scores or []):
            db.add(Grade(item_id=item.item_id, participant_id=line.participant_id, score=Decimal(score),
                         feedback="Good work." if score >= best * 0.8 else ""))
    db.commit()
    return f"{'created' if added else 'exists '}  DEMO WORK  {len(DEMO_STUDENTS)} fake students, {len(DEMO_ITEMS)} items"
