"""Education tables: the approved 17, the database's own rules, and the demo course."""
import uuid

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from app.core.models import Role
from app.core.seed import seed_demo_users
from app.config import settings
from app.database import engine
from app.education.models import (Course, CourseAssignment, Enrollment, GeneratedEducationalContent, Lecture,
                                  LectureMaterial)
from app.education.seed import seed_demo_course, seed_demo_work
from tests.test_roles import TEST_PASSWORDS

APPROVED = {"course", "course_assignment", "enrollment", "lecture", "lecture_material", "lecture_concept",
            "generated_educational_content", "quiz", "quiz_question", "answer_option", "answer_key", "quiz_attempt",
            "student_answer", "question_evaluation", "assessment_result", "tutor_session", "tutor_message",
            # course management, branch frontend2-backend-demo
            "participant", "announcement", "grade_item", "grade", "submission",
            # Nexora, branch Nexora_EDU_branch
            "submission_file", "item_question", "item_answer", "item_comment", "notification",
            # Nexora update, branch NEXORA_EDU_WELLBEING_FINAL: Dalil's first visit (part 5)
            "dalil_seen",
            # the study timer's finished rounds (part 6)
            "study_round"}


def test_exactly_the_approved_tables_exist(migrated):
    assert set(inspect(engine).get_table_names(schema="education")) == APPROVED and len(APPROVED) == 29


def test_only_the_answer_key_table_holds_the_correct_option(migrated):
    holders = [t for t in APPROVED for c in inspect(engine).get_columns(t, schema="education")
               if c["name"] == "correct_option_id"]
    assert holders == ["answer_key"]


def test_published_content_must_be_reviewed(db, make_user):
    professor = make_user(Role.PROFESSOR)
    course = Course(code="X1", title="X")
    db.add(course)
    db.flush()
    lecture = Lecture(course_id=course.course_id, title="L", sequence=1)
    db.add(lecture)
    db.flush()
    material = LectureMaterial(lecture_id=lecture.lecture_id, uploaded_by=professor.user_id, file_name="a.pdf",
                               media_type="application/pdf", size_bytes=1, storage_uri="a.pdf")
    db.add(material)
    db.flush()
    db.add(GeneratedEducationalContent(lecture_id=lecture.lecture_id, material_id=material.material_id,
                                       content_type="SUMMARY", version=1, body={}, citations=[], status="PUBLISHED"))
    with pytest.raises(IntegrityError, match="ck_content_published_is_reviewed"):
        db.commit()


def test_a_student_is_enrolled_in_a_course_only_once(db, make_user):
    student = make_user(Role.STUDENT)
    course = Course(course_id=uuid.uuid4(), code="X1", title="X")
    db.add(course)
    db.flush()
    db.add_all([Enrollment(student_id=student.user_id, course_id=course.course_id) for _ in range(2)])
    with pytest.raises(IntegrityError, match="uq_enrollment_student_course"):
        db.commit()


def test_demo_course_is_safe_to_create_twice(db):
    seed_demo_users(db, settings.model_copy(update=TEST_PASSWORDS))
    assert seed_demo_course(db).startswith("created") and seed_demo_course(db).startswith("exists")
    for table in (Course, CourseAssignment, Enrollment):
        assert db.scalar(select(func.count()).select_from(table)) == 1


def test_demo_work_is_safe_to_create_twice_and_keeps_the_draft_from_students(db):
    from app.education.models import Grade, GradeItem, Participant, Submission
    seed_demo_users(db, settings.model_copy(update=TEST_PASSWORDS))
    seed_demo_course(db)
    assert seed_demo_work(db).startswith("created") and seed_demo_work(db).startswith("exists")
    counts = {t.__name__: db.scalar(select(func.count()).select_from(t)) for t in (Participant, GradeItem, Grade, Submission)}
    assert counts == {"Participant": 5, "GradeItem": 4, "Grade": 10, "Submission": 1}
    items = {i.title: i for i in db.scalars(select(GradeItem))}
    assert sum(i.shown_at is None for i in items.values()) == 1  # one draft
    assert items["Assignment 1: Activation functions"].published_at is not None  # graded and shown
    assert items["Midterm exam"].published_at is None  # graded, still hidden
