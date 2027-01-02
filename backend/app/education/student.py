"""Student side: published content, the tutor and practice quizzes.

- A student reaches only lectures of courses they are enrolled in, and sees only PUBLISHED content.
- They can open a cleaned copy (sharing.py) of the file that published content was made from, and no other upload.
- The tutor and practice quizzes open when the lecture has at least one published item, and use the file it
  was made from, never a newer file the professor has not published from.
- Chats, quizzes and results are private: every query here filters on the student's own id, and no route for
  another role reads them.
- A student can also study their own files (own_files.py). Such a lecture has an owner and no course; only the owner
  can open it, and the tutor and the quizzes below work on it without anything being published.
- Answer keys: read only to grade, and to review or discuss the student's own SUBMITTED practice attempt.
"""
import re
import uuid
from collections import Counter
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.core.service import now
from app.database import SessionLocal
from app.education import ai, jobs, notifications, revision
from app.education.lectures import Refused, doc_id, lecture_view, my_lecture, newest_ready
from app.education.models import (AnswerKey, AnswerOption, AssessmentResult, AttemptStatus, ContentStatus,
                                  ContentType, Course, Enrollment, EnrollmentStatus,
                                  GeneratedEducationalContent as Content, Lecture, LectureConcept, LectureMaterial,
                                  QuestionEvaluation, Quiz, QuizAttempt, QuizMode, QuizQuestion, QuizStatus, Sender,
                                  StudentAnswer, TutorMessage, TutorMode, TutorSession)
from smartcampus.features.explain import ExplanationSession, answer, quiz_followup_session
from smartcampus.features.quiz import generate as generate_quiz

AVOID_LAST = 30  # questions the next quiz should not repeat


# ---------- access ----------

def my_courses(db: Session, student_id: uuid.UUID) -> list[Course]:
    return list(db.scalars(select(Course).join(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.status == EnrollmentStatus.ACTIVE.value).order_by(Course.code)))


def enrolled(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> bool:
    return db.scalar(select(Enrollment.enrollment_id).where(
        Enrollment.student_id == student_id, Enrollment.course_id == course_id,
        Enrollment.status == EnrollmentStatus.ACTIVE.value)) is not None


def published(db: Session, lecture_id: uuid.UUID) -> list[Content]:
    """Newest first. Of the summaries only the newest counts; every explanation has its own topic."""
    rows = db.scalars(select(Content).where(
        Content.lecture_id == lecture_id, Content.status == ContentStatus.PUBLISHED.value)
        .order_by(Content.published_at.desc()))
    result, has_summary = [], False
    for content in rows:
        if content.content_type == ContentType.SUMMARY.value:
            if has_summary:
                continue
            has_summary = True
        result.append(content)
    return result


def own_content(db: Session, lecture_id: uuid.UUID) -> list[Content]:
    """The newest AI summary of the student's own file. No professor reviewed it, and the website says so."""
    return list(db.scalars(select(Content).where(Content.lecture_id == lecture_id)
                           .order_by(Content.version.desc()).limit(1)))


def open_lecture(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> tuple[Lecture, list[Content]]:
    """The lecture and its published content. Not enrolled or nothing published: the same 404, so a student
    cannot find out what a professor is preparing. A student's own file opens for its owner only."""
    lecture = db.get(Lecture, lecture_id)
    if lecture and lecture.owner_id is not None:
        if lecture.owner_id != student_id:
            raise Refused("Unknown lecture", 404)
        return lecture, own_content(db, lecture_id)
    open_now = lecture and lecture.hidden_at is None and enrolled(db, student_id, lecture.course_id)
    content = published(db, lecture_id) if open_now else []
    if not content:
        raise Refused("Unknown lecture", 404)
    return lecture, content


def study_material(db: Session, lecture: Lecture, content: list[Content]) -> uuid.UUID:
    """The file the tutor and the quizzes read."""
    if lecture.owner_id is None:
        return content[0].material_id
    material = newest_ready(db, lecture.lecture_id)
    if material is None:
        raise Refused("This file is not ready yet. Wait until it is processed.")
    return material.material_id


def files(db: Session, lecture: Lecture, content: list[Content]) -> list[LectureMaterial]:
    """The original files the published content was made from. Other uploads of the lecture stay hidden."""
    if lecture.owner_id is not None:
        return list(db.scalars(select(LectureMaterial).where(LectureMaterial.lecture_id == lecture.lecture_id)))
    return [db.get(LectureMaterial, material_id) for material_id in dict.fromkeys(c.material_id for c in content)]


def open_file(db: Session, student_id: uuid.UUID, file_id: uuid.UUID) -> LectureMaterial:
    material = db.get(LectureMaterial, file_id)
    if material is None:
        raise Refused("Unknown file", 404)
    lecture, content = open_lecture(db, student_id, material.lecture_id)
    if material not in files(db, lecture, content):
        raise Refused("Unknown file", 404)
    return material


def file_view(m: LectureMaterial) -> dict:
    return {"file_id": str(m.material_id), "file_name": m.file_name, "media_type": m.media_type}


def lectures(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> list[dict]:
    if not enrolled(db, student_id, course_id):
        raise Refused("Unknown course", 404)
    rows = db.scalars(select(Lecture).where(Lecture.course_id == course_id, Lecture.hidden_at.is_(None))
                      .order_by(Lecture.sequence))
    return [lecture_view(lecture) for lecture in rows if published(db, lecture.lecture_id)]


def published_view(c: Content) -> dict:
    return {"content_id": str(c.content_id), "content_type": c.content_type, "title": c.body.get("title"),
            "text": ai.readable(c.body.get("text")), "slides": ai.slides_of(c.citations), "file_id": str(c.material_id),
            "uncertainties": [ai.readable(u) for u in c.body.get("uncertainties", [])], "published_at": c.published_at, "writer": c.writer}


# ---------- tutor ----------

def start_session(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID, mode: TutorMode,
                  level: int | None = None) -> TutorSession:
    """`level` (Dalil's five books, update spec D4) is kept only while the setting is on; until Maya has checked it,
    a level sent by the page is ignored."""
    open_lecture(db, student_id, lecture_id)
    session = TutorSession(session_id=uuid.uuid4(), student_id=student_id, lecture_id=lecture_id, mode=mode.value,
                           started_at=now(), level=level if settings.dalil_levels else None)
    db.add(session)
    db.commit()
    return session


def my_sessions(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> list[TutorSession]:
    return list(db.scalars(select(TutorSession).where(
        TutorSession.student_id == student_id, TutorSession.lecture_id == lecture_id)
        .order_by(TutorSession.started_at.desc())))


def my_session(db: Session, student_id: uuid.UUID, session_id: uuid.UUID) -> TutorSession:
    session = db.get(TutorSession, session_id)
    if session is None or session.student_id != student_id:
        raise Refused("Unknown chat", 404)
    return session


def session_view(s: TutorSession) -> dict:
    return {"session_id": str(s.session_id), "lecture_id": str(s.lecture_id), "mode": s.mode,
            "level": s.level, "started_at": s.started_at}


def message_view(m: TutorMessage) -> dict:
    return {"message_id": str(m.message_id), "sender": m.sender, "text": ai.readable(m.text),
            "slides": ai.slides_of(m.citations), "quote": m.quote, "sent_at": m.sent_at,
            "found": m.covered != "no" if m.sender == Sender.TUTOR.value else None, "writer": m.writer}


def messages(db: Session, session_id: uuid.UUID) -> list[TutorMessage]:
    return list(db.scalars(select(TutorMessage).where(TutorMessage.session_id == session_id)
                           .order_by(TutorMessage.sent_at)))


def ask(db: Session, student_id: uuid.UUID, session_id: uuid.UUID, text: str, attempt_id: uuid.UUID | None,
        question_id: uuid.UUID | None, quote: dict | None = None, writer: str | None = None) -> dict:
    session = my_session(db, student_id, session_id)
    lecture, content = open_lecture(db, student_id, session.lecture_id)  # still enrolled and still published
    material_id = study_material(db, lecture, content)
    checked = checked_quote(db, session, content, quote)  # only text this student may read
    if question_id is not None:  # "ask about this question": only after the student submitted the quiz
        attempt = my_attempt(db, student_id, attempt_id)
        quiz = my_quiz(db, student_id, attempt.quiz_id)
        if attempt.status != AttemptStatus.SUBMITTED.value or quiz.lecture_id != session.lecture_id \
                or question_id not in {q.question_id for q in quiz.questions}:
            raise Refused("You can ask about a question only after submitting its quiz")
        material_id = quiz.material_id
    return jobs.start(student_id, "TUTOR",
                      lambda progress: _ask(session_id, material_id, text, attempt_id, question_id, progress,
                                            checked),
                      about=session.lecture_id,
                      steps=(ai.FIND, ai.WRITE, ai.CHECK) if settings.tutor_ai_checks else (ai.FIND, ai.WRITE),
                      writer=writer)


# ---------- read mode: a question about a selected part ----------

QUOTE_LIMIT = 2000
WORD = re.compile(r"\w+", re.UNICODE)
KIND = {"SUMMARY": "summary", "EXPLANATION": "explanation", "ANSWER": "tutor answer", "OWN_SUMMARY": "summary"}


def _words(text: str) -> list[str]:
    return [w.lower() for w in WORD.findall(text or "")]


def _found_in(selected: str, source: str) -> bool:
    """The selection comes from the page, so it is only a pointer. It must be words of the server's own text, in
    order. Formulas and chips render differently from their source, so words the source does not have are skipped,
    but most of the selection must match."""
    picked, known = _words(selected), _words(source)
    vocabulary = set(known)
    kept = [w for w in picked if w in vocabulary]
    if not kept or len(kept) < 0.6 * len(picked):
        return False
    position = 0
    for word in kept:  # in the same order as in the source
        try:
            position = known.index(word, position) + 1
        except ValueError:
            return False
    return True


def checked_quote(db: Session, session: TutorSession, readable: list[Content], quote: dict | None) -> dict | None:
    """The selected part, checked against text this person may read: a summary or explanation in `readable` (a
    student's published content of this lecture, or all of the professor's), or an answer in the same chat. The slides
    come from the server's citations, never from the page."""
    if not quote:
        return None
    text = " ".join((quote.get("text") or "").split())[:QUOTE_LIMIT]
    if quote.get("content_id"):
        content = next((c for c in readable if c.content_id == quote["content_id"]), None)
        if content is None:
            raise Refused("You can't ask about that text", 404)
        source, slides = ai.readable(content.body.get("text")), ai.slides_of(content.citations)
        kind = "OWN_SUMMARY" if session.student_id and db.get(Lecture, content.lecture_id).owner_id else \
            content.content_type
        about = {"content_id": str(content.content_id), "title": content.body.get("title")}
    elif quote.get("message_id"):
        message = db.get(TutorMessage, quote["message_id"])
        if message is None or message.session_id != session.session_id or message.sender != Sender.TUTOR.value:
            raise Refused("You can't ask about that answer", 404)
        source, slides, kind = ai.readable(message.text), ai.slides_of(message.citations), "ANSWER"
        about = {"message_id": str(message.message_id), "title": None}
    else:
        raise Refused("Say which text the selected part comes from")
    if not _found_in(text, source):
        raise Refused("The selected part is not in that text. Select it again.")
    return {"kind": kind, **about, "text": text, "slides": slides}


def _selected(quote: dict) -> str:
    """The selected part as the AI reads it: a turn before the question, so the search still uses the question
    (rewritten with this context) and the lecture file stays the only source for the answer."""
    title = f' "{quote["title"]}"' if quote.get("title") else ""
    slides = f" It cites slides {', '.join(map(str, quote['slides']))}." if quote["slides"] else ""
    return (f"I selected this part of the {KIND.get(quote['kind'], 'text')}{title}.{slides}\n"
            f"\"\"\"\n{quote['text']}\n\"\"\"\nMy next question is about it.")


def _turns(m: TutorMessage, mode: str) -> list[dict]:
    if m.sender == Sender.TUTOR.value:
        return [{"role": "tutor", "content": m.text, "mode": mode}]
    asked = [{"role": "student", "content": m.text, "mode": mode}]
    return ([{"role": "student", "content": _selected(m.quote), "mode": mode}] if m.quote else []) + asked


def _ask(session_id, material_id, text, attempt_id, question_id, progress, quote: dict | None = None) -> dict:
    asked_at = now()
    with SessionLocal() as db:
        session = db.get(TutorSession, session_id)
        material = db.get(LectureMaterial, material_id)
        lecture = ai.open_lecture(doc_id(material), material.file_name)
        mode = session.mode.lower()
        chat = _question_context(db, attempt_id, question_id) if question_id else ExplanationSession()
        # the AI knows two roles: the person asking (student or professor) and the tutor
        chat.history = [t for m in messages(db, session_id) for t in _turns(m, mode)]
        if quote:
            chat.history.append({"role": "student", "content": _selected(quote), "mode": mode})
        lecture.on_step = progress
        # a student's tutor is Dalil (update spec D4); the level only while the setting is on
        student_tutor = session.student_id is not None
        turn = answer(lecture, chat, text, mode, verify=settings.tutor_ai_checks,
                      name="Dalil" if student_tutor else None,
                      level=session.level if student_tutor and settings.dalil_levels else None)
        output = turn["output"]
        if output is None:
            raise ai.AIError(ai.friendly(turn.get("error")))
        reply = output["answer"]
        if output.get("follow_up") and output["follow_up"] not in reply:
            reply += "\n\n" + output["follow_up"]
        # both are saved together, so a failed answer leaves no half conversation
        message = TutorMessage(message_id=uuid.uuid4(), session_id=session_id, sender=Sender.TUTOR.value, text=reply,
                               citations=ai.cited(reply, output["citations"]), quote=quote, sent_at=now(),
                               covered=output["covered_by_lecture"], **ai.made_by(lecture))
        asker = Sender.STUDENT if session.student_id else Sender.PROFESSOR
        db.add_all([TutorMessage(session_id=session_id, sender=asker.value, text=text, citations=[], quote=quote,
                                 sent_at=asked_at), message])
        db.commit()
        return {"message": {**message_view(message), "sent_at": message.sent_at.isoformat()},
                "covered_by_lecture": output["covered_by_lecture"]}


def _question_context(db: Session, attempt_id, question_id) -> ExplanationSession:
    question = db.get(QuizQuestion, question_id)
    key = db.get(AnswerKey, question_id)
    chosen = db.scalar(select(StudentAnswer.selected_option_id).where(
        StudentAnswer.attempt_id == attempt_id, StudentAnswer.question_id == question_id))
    ids = [o.option_id for o in question.options]
    return quiz_followup_session(
        {"stem": question.prompt, "options": [o.text for o in question.options],
         "answer_index": ids.index(key.correct_option_id), "explanation": key.explanation,
         "citations": question.citations}, ids.index(chosen))


# ---------- the professor's tutor: their own courses, drafts and hidden lectures included ----------

def professor_session_start(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID) -> TutorSession:
    my_lecture(db, professor_id, lecture_id)
    session = TutorSession(session_id=uuid.uuid4(), professor_id=professor_id, lecture_id=lecture_id,
                           mode=TutorMode.DIRECT.value, started_at=now())  # no study modes for professors
    db.add(session)
    db.commit()
    return session


def professor_sessions(db: Session, professor_id: uuid.UUID, lecture_id: uuid.UUID) -> list[TutorSession]:
    my_lecture(db, professor_id, lecture_id)
    return list(db.scalars(select(TutorSession).where(
        TutorSession.professor_id == professor_id, TutorSession.lecture_id == lecture_id)
        .order_by(TutorSession.started_at.desc())))


def professor_session(db: Session, professor_id: uuid.UUID, session_id: uuid.UUID) -> TutorSession:
    session = db.get(TutorSession, session_id)
    if session is None or session.professor_id != professor_id:
        raise Refused("Unknown chat", 404)
    my_lecture(db, professor_id, session.lecture_id)  # still teaching that course
    return session


def professor_ask(db: Session, professor_id: uuid.UUID, session_id: uuid.UUID, text: str,
                  quote: dict | None = None, writer: str | None = None) -> dict:
    session = professor_session(db, professor_id, session_id)
    material = newest_ready(db, session.lecture_id)
    if material is None:
        raise Refused("This lecture has no file ready yet. Upload it or wait until it is processed.")
    content = list(db.scalars(select(Content).where(Content.lecture_id == session.lecture_id)))
    checked = checked_quote(db, session, content, quote)
    return jobs.start(professor_id, "TUTOR",
                      lambda progress: _ask(session_id, material.material_id, text, None, None, progress, checked),
                      about=session.lecture_id,
                      steps=(ai.FIND, ai.WRITE, ai.CHECK) if settings.tutor_ai_checks else (ai.FIND, ai.WRITE),
                      writer=writer)


# ---------- practice quizzes ----------

def new_quiz(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID, questions: int, topic: str | None,
             writer: str | None = None) -> dict:
    lecture, content = open_lecture(db, student_id, lecture_id)
    material_id = study_material(db, lecture, content)
    return jobs.start(student_id, "PRACTICE_QUIZ",
                      lambda progress: _new_quiz(student_id, material_id, questions, topic, progress),
                      about=lecture_id, steps=(ai.WRITE, ai.CHECK) if settings.practice_ai_checks else (ai.WRITE,),
                      writer=writer)


def _new_quiz(student_id, material_id, count: int, topic: str | None, progress) -> dict:
    with SessionLocal() as db:
        material = db.get(LectureMaterial, material_id)
        lecture = ai.open_lecture(doc_id(material), material.file_name)
        concepts = list(db.scalars(select(LectureConcept).where(LectureConcept.lecture_id == material.lecture_id)
                                   .order_by(LectureConcept.name)))
        lecture.concepts = [{"id": f"c{n}", "name": c.name, "definition": c.definition, "slide_ids": c.citations}
                            for n, c in enumerate(concepts, 1)]
        lecture.avoid_questions = list(db.scalars(
            select(QuizQuestion.prompt).join(Quiz).where(
                Quiz.created_by == student_id, Quiz.lecture_id == material.lecture_id,
                Quiz.mode == QuizMode.SELF_PRACTICE.value)
            .order_by(Quiz.created_at.desc(), QuizQuestion.position).limit(AVOID_LAST)))
        lecture.on_step = progress
        made = generate_quiz(lecture, count, topic=topic, verify=settings.practice_ai_checks)
        questions = made["questions"][:count]
        if not questions:
            errors = [p["generation"]["error"] for p in made["parts"] if p["generation"]["error"]]
            raise ai.AIError(ai.friendly(errors[0] if errors else "no usable question"))
        quiz = save_quiz(db, student_id, material, questions, concepts, ai.made_by(lecture, "quiz"))
        lecture_row = db.get(Lecture, material.lecture_id)
        notifications.add(db, [student_id], "QUIZ_READY", f"Your practice quiz on {lecture_row.title} is ready",
                          {"quiz_id": str(quiz.quiz_id), "lecture_id": str(lecture_row.lecture_id)})
        db.commit()
        return {"quiz_id": str(quiz.quiz_id), "questions": len(questions), "requested": count}


def pick_concept(question: dict, concepts: list[LectureConcept]) -> LectureConcept | None:
    """The concept the AI named, else the one whose slides the question cites most, else none."""
    named = {f"c{n}": c for n, c in enumerate(concepts, 1)}.get(question.get("concept_id"))
    if named:
        return named
    shared = [(len(set(c.citations) & set(question["citations"])), c) for c in concepts]
    count, best = max(shared, key=lambda pair: pair[0], default=(0, None))
    return best if count else None


def save_quiz(db: Session, student_id, material: LectureMaterial, questions: list[dict], concepts,
              made: dict | None = None) -> Quiz:
    difficulty = Counter(q["difficulty"] for q in questions).most_common(1)[0][0].upper()
    quiz = Quiz(quiz_id=uuid.uuid4(), lecture_id=material.lecture_id, material_id=material.material_id,
                mode=QuizMode.SELF_PRACTICE.value, status=QuizStatus.READY.value, difficulty=difficulty, version=1,
                frozen=True, created_by=student_id, created_at=now(), **(made or {}))
    db.add(quiz)
    db.flush()
    for position, q in enumerate(questions, 1):
        concept = pick_concept(q, concepts)
        question = QuizQuestion(question_id=uuid.uuid4(), quiz_id=quiz.quiz_id, position=position, prompt=q["stem"],
                                concept_id=concept.concept_id if concept else None, points=1,
                                citations=q["citations"])
        db.add(question)
        db.flush()
        options = [AnswerOption(option_id=uuid.uuid4(), question_id=question.question_id, text=text, position=n)
                   for n, text in enumerate(q["options"], 1)]
        db.add_all(options)
        db.flush()
        wrong = [o for n, o in enumerate(options) if n != q["answer_index"]]
        reasons = dict(zip(wrong, q["distractor_rationales"]))
        why = "\n".join(f"- {o.text}: {reason}" for o, reason in reasons.items())
        # each wrong choice keeps its own reason (server only, shown after the quiz is finished)
        db.add(AnswerKey(question_id=question.question_id, correct_option_id=options[q["answer_index"]].option_id,
                         explanation=q["explanation"] + (f"\n\nWhy the other options are wrong:\n{why}" if why else ""),
                         wrong_reasons={str(o.option_id): reason for o, reason in reasons.items()} or None))
    return quiz


def my_quiz(db: Session, student_id: uuid.UUID, quiz_id: uuid.UUID) -> Quiz:
    quiz = db.scalar(select(Quiz).options(selectinload(Quiz.questions).selectinload(QuizQuestion.options))
                     .where(Quiz.quiz_id == quiz_id, Quiz.created_by == student_id,
                            Quiz.mode == QuizMode.SELF_PRACTICE.value))
    if quiz is None:
        raise Refused("Unknown quiz", 404)
    return quiz


def quiz_view(quiz: Quiz) -> dict:
    """Before submitting: questions and options only. No key, explanation, cited slides or concept."""
    return {"quiz_id": str(quiz.quiz_id), "lecture_id": str(quiz.lecture_id), "difficulty": quiz.difficulty,
            "created_at": quiz.created_at, "writer": quiz.writer,
            "questions": [{"question_id": str(q.question_id), "position": q.position, "prompt": q.prompt,
                           "points": q.points,
                           "options": [{"option_id": str(o.option_id), "text": o.text} for o in q.options]}
                          for q in quiz.questions]}


def my_quizzes(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> list[dict]:
    rows = db.execute(select(Quiz, QuizAttempt, AssessmentResult)
                      .outerjoin(QuizAttempt, QuizAttempt.quiz_id == Quiz.quiz_id)
                      .outerjoin(AssessmentResult, AssessmentResult.attempt_id == QuizAttempt.attempt_id)
                      .where(Quiz.created_by == student_id, Quiz.lecture_id == lecture_id,
                             Quiz.mode == QuizMode.SELF_PRACTICE.value)
                      .order_by(Quiz.created_at.desc(), QuizAttempt.started_at.desc())).all()
    quizzes: dict[uuid.UUID, dict] = {}
    for quiz, attempt, total in rows:
        entry = quizzes.setdefault(quiz.quiz_id, {"quiz_id": str(quiz.quiz_id), "difficulty": quiz.difficulty,
                                                  "created_at": quiz.created_at, "attempts": []})
        if attempt:
            entry["attempts"].append({"attempt_id": str(attempt.attempt_id), "status": attempt.status,
                                      "score": float(total.score) if total else None,
                                      "max_score": float(total.max_score) if total else None})
    return list(quizzes.values())


def start_attempt(db: Session, student_id: uuid.UUID, quiz_id: uuid.UUID) -> QuizAttempt:
    quiz = my_quiz(db, student_id, quiz_id)
    attempt = db.scalar(select(QuizAttempt).where(
        QuizAttempt.quiz_id == quiz_id, QuizAttempt.student_id == student_id,
        QuizAttempt.status == AttemptStatus.IN_PROGRESS.value).limit(1))
    if attempt is None:
        attempt = QuizAttempt(attempt_id=uuid.uuid4(), quiz_id=quiz_id, student_id=student_id,
                              status=AttemptStatus.IN_PROGRESS.value, started_at=now(), quiz_version=quiz.version)
        db.add(attempt)
        db.commit()
    return attempt


def my_attempt(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID | None, lock: bool = False) -> QuizAttempt:
    attempt = db.get(QuizAttempt, attempt_id, with_for_update=lock) if attempt_id else None
    if attempt is None or attempt.student_id != student_id:
        raise Refused("Unknown attempt", 404)
    return attempt


def _saved(db: Session, attempt_id: uuid.UUID) -> dict[uuid.UUID, StudentAnswer]:
    """The choices saved so far in this attempt. They can change until the student presses Finish."""
    return {a.question_id: a for a in db.scalars(select(StudentAnswer).where(StudentAnswer.attempt_id == attempt_id))}


def check_answer(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID, question_id: uuid.UUID,
                 option_id: uuid.UUID) -> dict:
    """Saves one choice of the student's own practice attempt that is still open, so the quiz can go on later
    (Maya 2027-01-02: step 4). A new choice for the same question replaces the old one. It says nothing about whether
    the choice is right: the answers come only after Finish."""
    attempt = my_attempt(db, student_id, attempt_id, lock=True)  # waits for a submit or another save of this attempt
    if attempt.status != AttemptStatus.IN_PROGRESS.value:
        raise Refused("This attempt was already submitted")
    quiz = my_quiz(db, student_id, attempt.quiz_id)  # SELF_PRACTICE quizzes of this student only
    question = next((q for q in quiz.questions if q.question_id == question_id), None)
    if question is None:
        raise Refused("Unknown question", 404)
    if option_id not in {o.option_id for o in question.options}:
        raise Refused("An answer is not one of the question's options", 422)
    db.execute(insert(StudentAnswer).values(answer_id=uuid.uuid4(), attempt_id=attempt_id, question_id=question_id,
                                            selected_option_id=option_id)
               .on_conflict_do_update(constraint="uq_student_answer_question",
                                      set_={"selected_option_id": option_id}))
    db.commit()
    return _saved_view(_saved(db, attempt_id)[question_id])


def _saved_view(given: StudentAnswer) -> dict:
    return {"question_id": str(given.question_id), "selected_option_id": str(given.selected_option_id)}


def checked_answers(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID) -> list[dict]:
    """The saved choices of an open attempt, for when the student comes back to the page: only the choices, nothing
    about whether they are right."""
    attempt = my_attempt(db, student_id, attempt_id)
    quiz = my_quiz(db, student_id, attempt.quiz_id)
    if attempt.status != AttemptStatus.IN_PROGRESS.value:
        return []
    saved = _saved(db, attempt_id)
    return [_saved_view(saved[q.question_id]) for q in quiz.questions if q.question_id in saved]


def submit(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID, answers: dict[uuid.UUID, uuid.UUID]) -> dict:
    """Graded by code, not by AI. Every question needs an answer. The answers sent now win over the saved choices; a
    saved choice counts for a question that is not sent. After this nothing can change any more."""
    attempt = my_attempt(db, student_id, attempt_id, lock=True)
    if attempt.status != AttemptStatus.IN_PROGRESS.value:
        raise Refused("This attempt was already submitted")
    quiz = my_quiz(db, student_id, attempt.quiz_id)
    saved = _saved(db, attempt_id)
    answers = {**{q: a.selected_option_id for q, a in saved.items()}, **answers}
    if set(answers) - {q.question_id for q in quiz.questions}:
        raise Refused("An answer is not one of the question's options", 422)
    empty = [q.position for q in quiz.questions if q.question_id not in answers]
    if empty:
        raise Refused("Answer every question of this quiz before submitting. Not answered yet: "
                      + ", ".join(map(str, empty)), 422)
    if any(answers[q.question_id] not in {o.option_id for o in q.options} for q in quiz.questions):
        raise Refused("An answer is not one of the question's options", 422)
    score = Decimal(0)
    for q in quiz.questions:
        key = db.get(AnswerKey, q.question_id)
        correct = answers[q.question_id] == key.correct_option_id
        points = Decimal(q.points if correct else 0)
        score += points
        row = saved.get(q.question_id)
        if row is None:
            row = StudentAnswer(answer_id=uuid.uuid4(), attempt_id=attempt_id, question_id=q.question_id,
                                selected_option_id=answers[q.question_id])
            db.add(row)
        row.selected_option_id = answers[q.question_id]
        db.flush()
        db.add(QuestionEvaluation(answer_id=row.answer_id, awarded_points=points, correct=correct,
                                  explanation=key.explanation))
    attempt.status, attempt.submitted_at = AttemptStatus.SUBMITTED.value, now()
    db.add(AssessmentResult(attempt_id=attempt_id, score=score, max_score=sum(q.points for q in quiz.questions)))
    db.commit()
    return review(db, student_id, attempt_id)


WHY_OTHERS = "\n\nWhy the other options are wrong:\n"


def reasons_of(key: AnswerKey, options: list[AnswerOption]) -> tuple[str, dict[str, str]]:
    """(why the right answer is right, {wrong option id: why it is wrong}). Quizzes made before 2 January 2027 have the
    reasons only inside the explanation text ("- option text: reason"); they are read back from there."""
    right, _, rest = key.explanation.partition(WHY_OTHERS)
    if key.wrong_reasons:
        return right, {o: r for o, r in key.wrong_reasons.items()}
    by_text = {o.text: str(o.option_id) for o in options if o.option_id != key.correct_option_id}
    found = {}
    for line in rest.splitlines():
        for text, option_id in by_text.items():
            if line.startswith(f"- {text}: "):
                found[option_id] = line[len(text) + 4:]
    return right, found


def review(db: Session, student_id: uuid.UUID, attempt_id: uuid.UUID) -> dict:
    """The student's own submitted practice attempt, with correct answers and explanations.
    my_quiz() finds only SELF_PRACTICE quizzes, so a live quiz (GRAD II) can never be shown here."""
    attempt = my_attempt(db, student_id, attempt_id)
    if attempt.status != AttemptStatus.SUBMITTED.value:
        raise Refused("Submit the quiz first")
    quiz = my_quiz(db, student_id, attempt.quiz_id)
    total = db.scalar(select(AssessmentResult).where(AssessmentResult.attempt_id == attempt_id))
    rows = {a.question_id: (a, e) for a, e in db.execute(
        select(StudentAnswer, QuestionEvaluation)
        .join(QuestionEvaluation, QuestionEvaluation.answer_id == StudentAnswer.answer_id)
        .where(StudentAnswer.attempt_id == attempt_id))}
    items, practised = [], {}
    for q in quiz.questions:
        given, evaluation = rows[q.question_id]
        concept = db.get(LectureConcept, q.concept_id) if q.concept_id else None
        if concept:
            practised.setdefault(concept.concept_id, (concept, []))[1].append(evaluation.correct)
        key = db.get(AnswerKey, q.question_id)
        right, wrong = reasons_of(key, q.options)
        items.append({"question_id": str(q.question_id), "position": q.position, "prompt": q.prompt,
                      "options": [{"option_id": str(o.option_id), "text": o.text,
                                   "why_wrong": ai.readable(wrong[str(o.option_id)]) if str(o.option_id) in wrong else None}
                                  for o in q.options],
                      # only after the quiz is finished: the reason for the right answer and for each wrong choice
                      "why_right": ai.readable(right),
                      "selected_option_id": str(given.selected_option_id), "correct": evaluation.correct,
                      "correct_option_id": str(key.correct_option_id),
                      "awarded_points": float(evaluation.awarded_points),
                      "explanation": ai.readable(evaluation.explanation), "slides": ai.slides_of(q.citations),
                      "concept": concept.name if concept else None})
    concepts = concept_views(practised, _readable_now(db, student_id, quiz.lecture_id))
    return {"attempt_id": str(attempt_id), "quiz_id": str(quiz.quiz_id), "submitted_at": attempt.submitted_at,
            "score": float(total.score), "max_score": float(total.max_score), "items": items,
            "revision": [c for c in concepts if c["weak"]],
            # every concept of this quiz, for the "Concepts in this quiz" table (weakest first)
            "concepts": [{"concept": c["concept"], "answered": c["answered"], "correct": c["correct"], "weak": c["weak"]}
                         for c in concepts]}


def _readable_now(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> list[Content]:
    """What the student may read at this moment. A result stays visible after leaving the course or after content
    is taken back, so the advice must not name content that is closed by then."""
    try:
        return open_lecture(db, student_id, lecture_id)[1]
    except Refused:
        return []


def concept_views(practised: dict[uuid.UUID, tuple[LectureConcept, list[bool]]], content: list[Content]) -> list[dict]:
    """Weakest first. Weak concepts also get revision advice."""
    view = []
    for concept, given in practised.values():
        share = sum(given) / len(given)
        weak = share < settings.weak_concept_below
        view.append({"concept": concept.name, "slides": ai.slides_of(concept.citations), "answered": len(given),
                     "correct": sum(given), "share_correct": round(share, 2), "weak": weak,
                     **(revision.advice(concept, content) if weak else {"read_again": [], "message": None})})
    return sorted(view, key=lambda v: (v["share_correct"], v["concept"]))


def concepts_practised(db: Session, student_id: uuid.UUID, lecture_id: uuid.UUID) -> list[dict]:
    """Calculated from the student's submitted practice answers when asked; nothing extra is stored.
    Weakest first. Questions without a concept are left out."""
    _, content = open_lecture(db, student_id, lecture_id)
    rows = db.execute(select(LectureConcept, QuestionEvaluation.correct)
                      .join(QuizQuestion, QuizQuestion.concept_id == LectureConcept.concept_id)
                      .join(Quiz, Quiz.quiz_id == QuizQuestion.quiz_id)
                      .join(StudentAnswer, StudentAnswer.question_id == QuizQuestion.question_id)
                      .join(QuestionEvaluation, QuestionEvaluation.answer_id == StudentAnswer.answer_id)
                      .join(QuizAttempt, QuizAttempt.attempt_id == StudentAnswer.attempt_id)
                      .where(QuizAttempt.student_id == student_id, Quiz.lecture_id == lecture_id,
                             Quiz.mode == QuizMode.SELF_PRACTICE.value)).all()
    found: dict[uuid.UUID, tuple[LectureConcept, list[bool]]] = {}
    for concept, correct in rows:
        found.setdefault(concept.concept_id, (concept, []))[1].append(correct)
    return concept_views(found, content)
