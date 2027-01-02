"""Update spec D1 (Maya 2027-01-01): a practice quiz answer is checked one question at a time. The server saves and
locks the answer first and only then returns the right one, of that question only."""
import json
import threading
import uuid

from sqlalchemy import func, select

from app.database import SessionLocal
from app.core.models import Role
from app.education import student as education_student
from app.education.models import AnswerKey, LectureConcept, QuizQuestion, Quiz, StudentAnswer
from tests.conftest import bearer
from tests.test_education import (PROF, STUD, Caller, assert_no_answers, campus, fake_ai, published, quiz,  # noqa: F401
                                  ready, search)


def _start(quiz):
    attempt_id = quiz.student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts", code=201)["attempt_id"]
    return attempt_id, quiz.student.get(f"{STUD}/quizzes/{quiz.quiz_id}")["questions"]


def _right(db, question):
    return str(db.get(AnswerKey, uuid.UUID(question["question_id"])).correct_option_id)


def _wrong(db, question):
    return next(o["option_id"] for o in question["options"] if o["option_id"] != _right(db, question))


def _check(caller, attempt_id, question_id, option_id, code=200):
    return caller.post(f"{STUD}/attempts/{attempt_id}/check", {"question_id": question_id, "option_id": option_id},
                       code)


def test_only_this_questions_answer_comes_back(quiz, db):
    attempt_id, questions = _start(quiz)
    first, *others = questions
    checked = _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    assert checked["question_id"] == first["question_id"] and checked["correct"] is False
    assert checked["correct_option_id"] == _right(db, first) and checked["explanation"]
    body = json.dumps(checked)
    for other in others:  # nothing about the other questions, also not hidden
        assert other["question_id"] not in body and _right(db, other) not in body
    assert_no_answers(json.dumps(quiz.student.get(f"{STUD}/quizzes/{quiz.quiz_id}")))


def test_the_answer_is_saved_before_the_right_one_is_returned_and_a_second_try_keeps_it(quiz, db):
    attempt_id, [first, *_] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    saved = db.scalar(select(StudentAnswer).where(StudentAnswer.attempt_id == uuid.UUID(attempt_id)))
    assert str(saved.selected_option_id) == _wrong(db, first)
    again = _check(quiz.student, attempt_id, first["question_id"], _right(db, first))
    assert again["selected_option_id"] == _wrong(db, first) and again["correct"] is False
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(StudentAnswer)
                     .where(StudentAnswer.attempt_id == uuid.UUID(attempt_id))) == 1


def test_two_checks_at_the_same_moment_keep_one_answer(quiz, db):
    attempt_id, [first, *_] = _start(quiz)
    options = [o["option_id"] for o in first["options"]][:2]
    ready_, errors, seen = threading.Barrier(2), [], []

    def check(option_id):
        try:
            with SessionLocal() as own:
                ready_.wait()
                seen.append(education_student.check_answer(own, quiz.student.user.user_id, uuid.UUID(attempt_id),
                                                           uuid.UUID(first["question_id"]), uuid.UUID(option_id)))
        except Exception as error:  # pragma: no cover - shown below
            errors.append(error)

    threads = [threading.Thread(target=check, args=(o,)) for o in options]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert seen[0]["selected_option_id"] == seen[1]["selected_option_id"]  # both see the one that was kept
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(StudentAnswer)
                     .where(StudentAnswer.attempt_id == uuid.UUID(attempt_id))) == 1


def test_the_locked_answers_are_there_after_closing_the_page(quiz, db):
    attempt_id, [first, second, third] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _right(db, first))
    _check(quiz.student, attempt_id, second["question_id"], _wrong(db, second))
    back = quiz.student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts")["attempt_id"]  # coming back: same attempt
    assert back == attempt_id
    checked = quiz.student.get(f"{STUD}/attempts/{attempt_id}/checked")
    assert [c["question_id"] for c in checked] == [first["question_id"], second["question_id"]]
    assert [c["correct"] for c in checked] == [True, False]
    assert third["question_id"] not in json.dumps(checked) and _right(db, third) not in json.dumps(checked)


def test_submit_keeps_the_locked_answers_and_scores_as_before(quiz, db):
    attempt_id, questions = _start(quiz)
    first = questions[0]
    _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    # the page sends all answers, even a different one for the locked question: the locked one wins
    answers = [{"question_id": q["question_id"], "option_id": _right(db, q)} for q in questions]
    result = quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})
    assert (result["score"], result["max_score"]) == (2, 3)
    item = next(i for i in result["items"] if i["question_id"] == first["question_id"])
    assert item["selected_option_id"] == _wrong(db, first) and item["correct"] is False
    assert quiz.student.get(f"{STUD}/attempts/{attempt_id}") == result  # the results page as today
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(StudentAnswer)
                     .where(StudentAnswer.attempt_id == uuid.UUID(attempt_id))) == 3


def test_submit_with_only_the_rest_of_the_answers_works_too(quiz, db):
    attempt_id, [first, *rest] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _right(db, first))
    answers = [{"question_id": q["question_id"], "option_id": _right(db, q)} for q in rest]
    assert quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})["score"] == 3


def test_no_check_after_submitting(quiz, db):
    attempt_id, questions = _start(quiz)
    answers = [{"question_id": q["question_id"], "option_id": _right(db, q)} for q in questions]
    quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})
    _check(quiz.student, attempt_id, questions[0]["question_id"], _wrong(db, questions[0]), 409)
    assert quiz.student.get(f"{STUD}/attempts/{attempt_id}/checked") == []


def test_wrong_question_or_option_is_refused_and_saves_nothing(quiz, db):
    attempt_id, [first, second, _] = _start(quiz)
    _check(quiz.student, attempt_id, str(uuid.uuid4()), first["options"][0]["option_id"], 404)
    _check(quiz.student, attempt_id, first["question_id"], second["options"][0]["option_id"], 422)
    assert db.scalar(select(func.count()).select_from(StudentAnswer)) == 0


def test_only_the_students_own_attempt(quiz, db, client, signed_in):
    attempt_id, [first, *_] = _start(quiz)
    option = first["options"][0]["option_id"]
    _check(quiz.other_student, attempt_id, first["question_id"], option, 404)
    quiz.other_student.get(f"{STUD}/attempts/{attempt_id}/checked", 404)
    for role in (Role.PROFESSOR, Role.THERAPIST, Role.SECURITY):
        _, token = signed_in(role)
        response = client.post(f"{STUD}/attempts/{attempt_id}/check", headers=bearer(token),
                               json={"question_id": first["question_id"], "option_id": option})
        assert response.status_code == 403, role
        assert client.get(f"{STUD}/attempts/{attempt_id}/checked", headers=bearer(token)).status_code == 403
    assert db.scalar(select(func.count()).select_from(StudentAnswer)) == 0


def test_a_quiz_that_is_not_the_students_practice_quiz_is_never_checked(quiz, db):
    """Professor quizzes keep the strict rule: no right answer before the end."""
    attempt_id, [first, *_] = _start(quiz)
    db.get(Quiz, uuid.UUID(quiz.quiz_id)).mode = "LIVE_CLASS"
    db.commit()
    _check(quiz.student, attempt_id, first["question_id"], _right(db, first), 404)
    quiz.student.get(f"{STUD}/attempts/{attempt_id}/checked", 404)
    assert db.scalar(select(func.count()).select_from(StudentAnswer)) == 0


def test_the_concept_comes_back_only_with_the_checked_answer(quiz, db):
    """For the small drawing beside the explanation (fix of 2027-01-02): the concept's name, after the answer is locked."""
    attempt_id, [first, *_] = _start(quiz)
    assert "concept" not in first  # not before the answer
    checked = _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    question = db.get(QuizQuestion, uuid.UUID(first["question_id"]))
    expected = db.get(LectureConcept, question.concept_id).name if question.concept_id else None
    assert checked["concept"] == expected
