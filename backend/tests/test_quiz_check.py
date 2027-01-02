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


def _saved(caller, attempt_id):
    return caller.get(f"{STUD}/attempts/{attempt_id}/checked")


def _count(db, attempt_id):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(StudentAnswer)
                     .where(StudentAnswer.attempt_id == uuid.UUID(attempt_id)))


def test_saving_a_choice_says_nothing_about_the_answer(quiz, db):
    attempt_id, questions = _start(quiz)
    first = questions[0]
    saved = _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    assert saved == {"question_id": first["question_id"], "selected_option_id": _wrong(db, first)}
    body = json.dumps(saved) + json.dumps(_saved(quiz.student, attempt_id))
    for q in questions:  # no right option, no explanation, no concept, not even hidden
        assert _right(db, q) not in body
    assert "correct" not in body and "explanation" not in body and "concept" not in body
    assert_no_answers(json.dumps(quiz.student.get(f"{STUD}/quizzes/{quiz.quiz_id}")))


def test_a_choice_can_change_until_finish_and_is_kept_once(quiz, db):
    attempt_id, [first, *_] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    again = _check(quiz.student, attempt_id, first["question_id"], _right(db, first))
    assert again["selected_option_id"] == _right(db, first)
    assert _count(db, attempt_id) == 1
    assert _saved(quiz.student, attempt_id) == [again]


def test_two_saves_at_the_same_moment_keep_one_choice(quiz, db):
    attempt_id, [first, *_] = _start(quiz)
    options = [o["option_id"] for o in first["options"]][:2]
    ready_, errors = threading.Barrier(2), []

    def save(option_id):
        try:
            with SessionLocal() as own:
                ready_.wait()
                education_student.check_answer(own, quiz.student.user.user_id, uuid.UUID(attempt_id),
                                               uuid.UUID(first["question_id"]), uuid.UUID(option_id))
        except Exception as error:  # pragma: no cover - shown below
            errors.append(error)

    threads = [threading.Thread(target=save, args=(o,)) for o in options]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert _count(db, attempt_id) == 1
    assert _saved(quiz.student, attempt_id)[0]["selected_option_id"] in options


def test_the_saved_choices_are_there_after_closing_the_page(quiz, db):
    attempt_id, [first, second, third] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _right(db, first))
    _check(quiz.student, attempt_id, second["question_id"], _wrong(db, second))
    back = quiz.student.post(f"{STUD}/quizzes/{quiz.quiz_id}/attempts")["attempt_id"]  # coming back: same attempt
    assert back == attempt_id
    saved = _saved(quiz.student, attempt_id)
    assert saved == [{"question_id": first["question_id"], "selected_option_id": _right(db, first)},
                     {"question_id": second["question_id"], "selected_option_id": _wrong(db, second)}]
    assert third["question_id"] not in json.dumps(saved)


def test_finish_refuses_while_a_question_is_empty_and_names_it(quiz, db):
    attempt_id, [first, second, third] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _right(db, first))
    sent = [{"question_id": first["question_id"], "option_id": _right(db, first)}]
    refused = quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": sent}, 422)
    assert "Not answered yet: 2, 3" in json.dumps(refused)
    assert quiz.student.get(f"{STUD}/attempts/{attempt_id}", 409)  # no result, no answers
    assert _saved(quiz.student, attempt_id)[0]["question_id"] == first["question_id"]  # still open, choice kept


def test_finish_uses_the_saved_choices_and_the_last_ones_sent(quiz, db):
    attempt_id, [first, second, third] = _start(quiz)
    _check(quiz.student, attempt_id, first["question_id"], _wrong(db, first))
    _check(quiz.student, attempt_id, second["question_id"], _right(db, second))
    # the page sends a changed choice for the first question and the third; the second comes from what was saved
    answers = [{"question_id": q["question_id"], "option_id": _right(db, q)} for q in (first, third)]
    result = quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})
    assert (result["score"], result["max_score"]) == (3, 3)
    assert all(i["correct"] for i in result["items"])
    assert quiz.student.get(f"{STUD}/attempts/{attempt_id}") == result
    assert _count(db, attempt_id) == 3


def test_after_finish_nothing_changes(quiz, db):
    attempt_id, questions = _start(quiz)
    answers = [{"question_id": q["question_id"], "option_id": _right(db, q)} for q in questions]
    quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})
    _check(quiz.student, attempt_id, questions[0]["question_id"], _wrong(db, questions[0]), 409)
    quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers}, 409)
    assert _saved(quiz.student, attempt_id) == []
    db.expire_all()
    kept = db.scalar(select(StudentAnswer).where(StudentAnswer.attempt_id == uuid.UUID(attempt_id),
                                                 StudentAnswer.question_id == uuid.UUID(questions[0]["question_id"])))
    assert str(kept.selected_option_id) == _right(db, questions[0])


def test_an_old_unfinished_attempt_still_finishes(quiz, db):
    """An attempt with answers saved by the old one-at-a-time check (before 2 January 2027) goes on as before."""
    attempt_id, [first, second, third] = _start(quiz)
    db.add(StudentAnswer(answer_id=uuid.uuid4(), attempt_id=uuid.UUID(attempt_id),
                         question_id=uuid.UUID(first["question_id"]), selected_option_id=uuid.UUID(_wrong(db, first))))
    db.commit()
    assert _saved(quiz.student, attempt_id)[0]["selected_option_id"] == _wrong(db, first)
    answers = [{"question_id": q["question_id"], "option_id": _right(db, q)} for q in (second, third)]
    assert quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})["score"] == 2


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


def test_a_quiz_that_is_not_the_students_practice_quiz_is_never_saved_here(quiz, db):
    """Professor quizzes keep their own rules: these routes are only for the student's practice quizzes."""
    attempt_id, [first, *_] = _start(quiz)
    db.get(Quiz, uuid.UUID(quiz.quiz_id)).mode = "LIVE_CLASS"
    db.commit()
    _check(quiz.student, attempt_id, first["question_id"], _right(db, first), 404)
    quiz.student.get(f"{STUD}/attempts/{attempt_id}/checked", 404)
    assert db.scalar(select(func.count()).select_from(StudentAnswer)) == 0


def test_the_result_has_every_concept_of_the_quiz_and_the_reasons(quiz, db):
    attempt_id, questions = _start(quiz)
    answers = [{"question_id": q["question_id"], "option_id": _wrong(db, questions[0]) if i == 0 else _right(db, q)}
               for i, q in enumerate(questions)]
    result = quiz.student.post(f"{STUD}/attempts/{attempt_id}/submit", {"answers": answers})
    names = {db.get(LectureConcept, c).name for q in questions
             if (c := db.get(QuizQuestion, uuid.UUID(q["question_id"])).concept_id)}
    assert {c["concept"] for c in result["concepts"]} == names
    assert sum(c["answered"] for c in result["concepts"]) == sum(1 for i in result["items"] if i["concept"])
    assert {c["concept"] for c in result["revision"]} <= names  # the weak ones only
    for item in result["items"]:
        assert item["why_right"]
        assert all(o["why_wrong"] is None for o in item["options"] if o["option_id"] == item["correct_option_id"])
