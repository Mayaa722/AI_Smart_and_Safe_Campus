"""Local classroom records and authorization for quiz analytics."""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3

from quiz_analytics import (OPTIONS, clean, digest, edition, envelope, individual_report, instant,
                            now, quiz_snapshot, reports, validate)

DATABASE = Path(__file__).parent / "run/classroom/quizzes.sqlite3"

ROSTER_REFERENCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS enrollment_reference (
    class_id TEXT NOT NULL, student_id TEXT NOT NULL, reference TEXT NOT NULL,
    PRIMARY KEY(class_id, student_id),
    FOREIGN KEY(class_id, student_id) REFERENCES enrollment(class_id, student_id)
)
"""

QUIZ_DRAFT_SCHEMA = """
CREATE TABLE IF NOT EXISTS quiz_draft (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES account(id),
    class_id TEXT NOT NULL REFERENCES classroom(id), lecture_id TEXT,
    source_name TEXT NOT NULL, title TEXT NOT NULL,
    revision INTEGER NOT NULL, items TEXT NOT NULL, updated_at TEXT NOT NULL
)
"""

LECTURE_ATTENDANCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS lecture_attendance (
    class_id TEXT NOT NULL, student_id TEXT NOT NULL, lecture_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('present', 'absent')), updated_at TEXT NOT NULL,
    PRIMARY KEY(class_id, student_id, lecture_sha256),
    FOREIGN KEY(class_id, student_id) REFERENCES enrollment(class_id, student_id)
)
"""

TEACHING_DECISION_SCHEMA = """
CREATE TABLE IF NOT EXISTS teaching_decision (
    id TEXT PRIMARY KEY, assignment_id TEXT NOT NULL REFERENCES assignment(id),
    instructor_id TEXT NOT NULL REFERENCES account(id), concept TEXT NOT NULL,
    action TEXT NOT NULL, recorded_at TEXT NOT NULL
)
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS account (
    id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, role TEXT NOT NULL
        CHECK (role IN ('instructor', 'student'))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_instructor ON account(role) WHERE role = 'instructor';
CREATE TABLE IF NOT EXISTS classroom (
    id TEXT PRIMARY KEY, course_id TEXT NOT NULL, title TEXT NOT NULL, section TEXT NOT NULL,
    data_kind TEXT NOT NULL, UNIQUE(course_id, section)
);
CREATE TABLE IF NOT EXISTS enrollment (
    class_id TEXT NOT NULL REFERENCES classroom(id), student_id TEXT NOT NULL REFERENCES account(id),
    PRIMARY KEY(class_id, student_id)
);
CREATE TABLE IF NOT EXISTS assignment (
    id TEXT PRIMARY KEY, class_id TEXT NOT NULL REFERENCES classroom(id), quiz_id TEXT NOT NULL,
    version INTEGER NOT NULL, fingerprint TEXT NOT NULL, edition TEXT NOT NULL, released_at TEXT,
    UNIQUE(class_id, quiz_id, version)
);
CREATE TABLE IF NOT EXISTS attempt (
    id TEXT PRIMARY KEY, assignment_id TEXT NOT NULL REFERENCES assignment(id),
    student_id TEXT NOT NULL REFERENCES account(id), delivery TEXT NOT NULL,
    submitted_at TEXT, responses TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_attempt ON attempt(assignment_id, student_id)
    WHERE submitted_at IS NULL;
CREATE TABLE IF NOT EXISTS key_review (
    assignment_id TEXT NOT NULL REFERENCES assignment(id), question_id TEXT NOT NULL,
    version INTEGER NOT NULL, review TEXT NOT NULL,
    PRIMARY KEY(assignment_id, question_id, version)
);
""" + ROSTER_REFERENCE_SCHEMA + ";"


def identifier(prefix):
    return prefix + "-" + secrets.token_hex(12)


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _draft_questions(items):
    questions = [item["question"] for item in items]
    reviews = [dict(approved=item["approved"] is True, key=q["answer_index"], concept=q["topic"])
               for item, q in zip(items, questions, strict=True)]
    return {"questions": questions}, reviews


class ClassroomQuizzes:
    def __init__(self, path=DATABASE):
        self.path = Path(path)

    @contextmanager
    def _db(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()

    def initialize(self):
        """Provision the first instructor from a local terminal."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db(write=True) as db:
            db.executescript(SCHEMA)
        with self._db(write=True) as db:
            if db.execute("SELECT 1 FROM account WHERE role='instructor'").fetchone():
                raise ValueError("An instructor code is already set up.")
            _, token = self._account(db, "instructor")
        return token

    def enabled(self):
        if not self.path.is_file():
            return False
        with self._db() as db:
            tables = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='account'").fetchone()
            return bool(tables and db.execute("SELECT 1 FROM account WHERE role='instructor'").fetchone())

    def _account(self, db, role):
        uid, token = identifier(role), secrets.token_urlsafe(32)
        db.execute("INSERT INTO account VALUES (?, ?, ?)", (uid, token_hash(token), role))
        return uid, token

    def _actor(self, db, token, role=None):
        actor = db.execute("SELECT id, role FROM account WHERE token_hash=?",
                           (token_hash(token or ""),)).fetchone()
        if actor is None or (role is not None and actor["role"] != role):
            raise PermissionError("This action requires an authorized classroom account.")
        return actor

    def identity(self, token):
        with self._db() as db:
            return dict(self._actor(db, token))

    def create_classroom(self, token, course_id, title, section, *, data_kind="synthetic"):
        parts = [clean(value) for value in (course_id, title, section)]
        if any(not value or len(value) > 160 for value in parts):
            raise ValueError("Enter a course code, title and class section.")
        class_id = identifier("class")
        if data_kind not in {"synthetic", "institution_approved"}:
            raise ValueError("Unknown classroom data kind.")
        with self._db(write=True) as db:
            self._actor(db, token, "instructor")
            if db.execute("SELECT 1 FROM classroom WHERE course_id=? AND section=?",
                          (parts[0], parts[2])).fetchone():
                raise ValueError("That course section already exists.")
            db.execute("INSERT INTO classroom VALUES (?, ?, ?, ?, ?)", (class_id, *parts, data_kind))
        return class_id

    def classrooms(self, token):
        with self._db() as db:
            self._actor(db, token, "instructor")
            return [dict(row) for row in db.execute("""
                SELECT c.*, COUNT(e.student_id) AS enrolled FROM classroom c
                LEFT JOIN enrollment e ON e.class_id=c.id GROUP BY c.id ORDER BY c.title, c.section
            """)]

    def enroll_student(self, token, class_id, reference=""):
        reference = clean(reference)
        if len(reference) > 80:
            raise ValueError("Keep the private roster reference to 80 characters or fewer.")
        with self._db(write=True) as db:
            self._actor(db, token, "instructor")
            self._class(db, class_id)
            learner, code = self._account(db, "student")
            db.execute("INSERT INTO enrollment VALUES (?, ?)", (class_id, learner))
            if reference:
                # Existing classroom databases predate optional instructor references.
                db.execute(ROSTER_REFERENCE_SCHEMA)
                db.execute("INSERT INTO enrollment_reference VALUES (?, ?, ?)", (class_id, learner, reference))
        return learner, code

    def instructor_roster_references(self, token, assignment_id):
        with self._db() as db:
            self._actor(db, token, "instructor")
            assignment, _ = self._assignment(db, assignment_id)
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='enrollment_reference'").fetchone():
                return {}
            return dict(db.execute("SELECT student_id, reference FROM enrollment_reference WHERE class_id=?",
                                   (assignment["class_id"],)).fetchall())

    def _class(self, db, class_id):
        row = db.execute("SELECT * FROM classroom WHERE id=?", (class_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown class section.")
        return dict(row)

    def quiz_drafts(self, token, *, lecture_id=None):
        with self._db() as db:
            owner = self._actor(db, token, "instructor")["id"]
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quiz_draft'").fetchone():
                return []
            return [dict(row) for row in db.execute("""
                SELECT d.id, d.title, d.lecture_id, d.source_name, c.title AS course, c.section
                FROM quiz_draft d JOIN classroom c ON c.id=d.class_id
                WHERE d.owner_id=? AND (? IS NULL OR d.lecture_id=?)
                ORDER BY d.updated_at DESC, d.id
            """, (owner, lecture_id, lecture_id))]

    def create_quiz_draft(self, token, class_id, title, *, lecture_id=None, source_name=""):
        title = clean(title)
        if not title:
            raise ValueError("Enter a quiz title.")
        with self._db(write=True) as db:
            owner = self._actor(db, token, "instructor")["id"]
            self._class(db, class_id)
            db.execute(QUIZ_DRAFT_SCHEMA)
            draft = identifier("draft")
            db.execute("INSERT INTO quiz_draft VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)",
                       (draft, owner, class_id, lecture_id or None, source_name, title, "[]", now()))
        return draft

    def _quiz_draft(self, db, token, draft_id):
        owner = self._actor(db, token, "instructor")["id"]
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quiz_draft'").fetchone():
            raise ValueError("This draft is no longer available.")
        row = db.execute("SELECT * FROM quiz_draft WHERE id=? AND owner_id=?", (draft_id, owner)).fetchone()
        if row is None:
            raise ValueError("This draft is no longer available.")
        return {**row, "items": json.loads(row["items"])}

    def quiz_draft(self, token, draft_id):
        with self._db() as db:
            return self._quiz_draft(db, token, draft_id)

    def save_quiz_draft(self, token, draft_id, revision, *, title, items):
        title = clean(title)
        if not title:
            raise ValueError("Enter a quiz title.")
        with self._db(write=True) as db:
            draft = self._quiz_draft(db, token, draft_id)
            if revision != draft["revision"]:
                raise ValueError("This draft changed in another view. Open the latest draft before editing.")
            if items:
                quiz, reviews = _draft_questions(items)
                # Reuse the publication shape checks, without requiring approval to save a draft.
                quiz_snapshot(quiz, [{**review, "approved": True} for review in reviews])
                if len({item["id"] for item in items}) != len(items):
                    raise ValueError("The draft contains repeated question identifiers.")
                lecture = draft["lecture_id"] or ""
                if any(not lecture or not re.fullmatch(re.escape(lecture[:12]) + r":p[1-9]\d*", sid)
                       for question in quiz["questions"] for sid in question.get("citations", [])):
                    raise ValueError("Citations must belong to the draft's linked lecture.")
            db.execute("UPDATE quiz_draft SET title=?, items=?, revision=revision+1, updated_at=? WHERE id=?",
                       (title, encode(items), now(), draft_id))

    def publish_quiz_draft(self, token, draft_id, revision):
        with self._db(write=True) as db:
            draft = self._quiz_draft(db, token, draft_id)
            if revision != draft["revision"]:
                raise ValueError("The draft changed. Review the latest saved questions before publishing.")
            quiz, reviews = _draft_questions(draft["items"])
            lecture_id = draft["lecture_id"] or draft_id
            quiz_id = "quiz-" + digest([draft["class_id"], draft_id])[:24]
            return self._publish(db, draft["owner_id"], draft["class_id"], lecture_id, draft["title"],
                                 quiz, reviews, quiz_id, origin="instructor_authored")

    def publish(self, token, class_id, lecture_id, title, quiz, reviews):
        with self._db(write=True) as db:
            reviewer = self._actor(db, token, "instructor")["id"]
            lecture_id, title = clean(lecture_id), clean(title)
            if not lecture_id or not title:
                raise ValueError("Publication needs a lecture ID and quiz title.")
            quiz_id = "quiz-" + digest([class_id, lecture_id])[:24]
            return self._publish(db, reviewer, class_id, lecture_id, title, quiz, reviews, quiz_id)

    def _publish(self, db, reviewer, class_id, lecture_id, title, quiz, reviews, quiz_id,
                 *, origin="normalized_generator_export"):
        classroom = self._class(db, class_id)
        roster = [row[0] for row in db.execute(
            "SELECT student_id FROM enrollment WHERE class_id=? ORDER BY student_id", (class_id,))]
        if not roster:
            raise ValueError("Enroll students before publishing a classroom quiz.")
        reviewed = quiz_snapshot(quiz, reviews)
        signature = digest([reviewed, roster, title])
        latest = db.execute("""SELECT id, version, fingerprint FROM assignment
                               WHERE class_id=? AND quiz_id=? ORDER BY version DESC LIMIT 1""",
                            (class_id, quiz_id)).fetchone()
        if latest and latest["fingerprint"] == signature:
            return latest["id"]
        version = latest["version"] + 1 if latest else 1
        assignment_id, stamp = identifier("assignment"), now()
        published = edition(assignment_id, class_id, lecture_id, quiz_id, version, title,
                            roster, reviewer, stamp, reviewed, origin=origin)
        validate(envelope(classroom, [published], [], [], stamp))
        db.execute("INSERT INTO assignment VALUES (?, ?, ?, ?, ?, ?, NULL)",
                   (assignment_id, class_id, quiz_id, version, signature, encode(published)))
        return assignment_id

    def _assignment(self, db, assignment_id, learner=None):
        row = db.execute("SELECT * FROM assignment WHERE id=?", (assignment_id,)).fetchone()
        if row is None:
            raise PermissionError("Quiz assignment is unavailable.")
        published = json.loads(row["edition"])
        if learner is not None:
            enrolled = db.execute("SELECT 1 FROM enrollment WHERE class_id=? AND student_id=?",
                                  (row["class_id"], learner)).fetchone()
            if not enrolled or learner not in published["assignment"]["roster"]:
                raise PermissionError("Quiz assignment is unavailable.")
        return row, published

    def assignments(self, token, *, lecture_id=None):
        with self._db() as db:
            actor = self._actor(db, token)
            sql = """SELECT a.id, a.edition, a.released_at, c.title, c.section, c.data_kind
                     FROM assignment a JOIN classroom c ON c.id=a.class_id"""
            params = ()
            if actor["role"] == "student":
                sql += " JOIN enrollment e ON e.class_id=a.class_id WHERE e.student_id=?"
                params = (actor["id"],)
            result = []
            for row in db.execute(sql + " ORDER BY a.rowid DESC", params):
                assignment = json.loads(row["edition"])["assignment"]
                if lecture_id is not None and assignment["lecture_id"] != lecture_id:
                    continue
                if actor["role"] == "student" and actor["id"] not in assignment["roster"]:
                    continue
                result.append(dict(id=row["id"], title=assignment["quiz_title"], version=assignment["quiz_version"],
                                   course=row["title"], section=row["section"], data_kind=row["data_kind"],
                                   released_at=row["released_at"]))
            return result

    def practice_is_restricted(self, token, lecture_id):
        with self._db() as db:
            learner = self._actor(db, token, "student")["id"]
            matches = db.execute("""
                SELECT a.edition FROM assignment a JOIN enrollment e ON e.class_id=a.class_id
                WHERE e.student_id=? AND a.released_at IS NULL
            """, (learner,))
            for row in matches:
                assigned = json.loads(row["edition"])["assignment"]
                if assigned["lecture_id"] == lecture_id and learner in assigned["roster"]:
                    return True
        return False

    def start_attempt(self, token, assignment_id, *, assisted=False):
        if type(assisted) is not bool:
            raise ValueError("Choose whether the quiz is assisted.")
        with self._db(write=True) as db:
            learner = self._actor(db, token, "student")["id"]
            row, published = self._assignment(db, assignment_id, learner)
            if row["released_at"]:
                raise ValueError("This quiz is closed for submissions.")
            open_attempt = self._attempt(db, assignment_id, learner)
            if open_attempt:
                return open_attempt["id"]
            attempt_id, stamp = identifier("attempt"), now()
            rng = secrets.SystemRandom()
            delivery = dict(attempt_id=attempt_id, assignment_id=assignment_id, student_pseudo_id=learner,
                            quiz_version=row["version"], delivered_at=stamp, recorded_at=stamp, assisted=assisted,
                            items=[dict(**item, option_order=rng.sample(list(OPTIONS), len(OPTIONS)))
                                   for item in published["assignment"]["items"]])
            db.execute("INSERT INTO attempt VALUES (?, ?, ?, ?, NULL, NULL)",
                       (attempt_id, assignment_id, learner, encode(delivery)))
        return attempt_id

    def _attempt(self, db, assignment_id, learner):
        return db.execute("""SELECT * FROM attempt
                             WHERE assignment_id=? AND student_id=? AND submitted_at IS NULL""",
                          (assignment_id, learner)).fetchone()

    def student_quiz(self, token, assignment_id):
        with self._db() as db:
            learner = self._actor(db, token, "student")["id"]
            row, published = self._assignment(db, assignment_id, learner)
            attempt = self._attempt(db, assignment_id, learner)
            completed = db.execute("""SELECT COUNT(*) FROM attempt WHERE assignment_id=? AND student_id=?
                                      AND submitted_at IS NOT NULL""", (assignment_id, learner)).fetchone()[0]
            view = dict(completed=completed, questions=[], attempt_id=None)
            if attempt and not row["released_at"]:
                items = {item["question_id"]: item for item in published["items"]}
                view["attempt_id"] = attempt["id"]
                for shown in json.loads(attempt["delivery"])["items"]:
                    qid = shown["question_id"]
                    options = {opt["option_id"]: opt["text"] for opt in items[qid]["options"]}
                    view["questions"].append(dict(stem=items[qid]["stem"], question_id=qid,
                                                  options=[options[oid] for oid in shown["option_order"]]))
            return view

    def submit(self, token, attempt_id, answers):
        with self._db(write=True) as db:
            learner = self._actor(db, token, "student")["id"]
            attempt = db.execute("SELECT * FROM attempt WHERE id=? AND student_id=?",
                                 (attempt_id, learner)).fetchone()
            if attempt is None:
                raise PermissionError("Quiz attempt is unavailable.")
            assignment, _ = self._assignment(db, attempt["assignment_id"], learner)
            delivery = json.loads(attempt["delivery"])
            items = {item["question_id"]: item for item in delivery["items"]}
            if set(answers) != items.keys() or any(choice is not None and (
                    type(choice) is not int or choice not in range(4)) for choice in answers.values()):
                raise ValueError("Submit one option or an explicit omission for every question.")
            if attempt["submitted_at"]:
                saved = {row["question_id"]: row.get("display_index") for row in json.loads(attempt["responses"])}
                if saved != answers:
                    raise ValueError("This attempt is finalized. Start a retake to submit different answers.")
                return attempt["submitted_at"]
            if assignment["released_at"]:
                raise ValueError("This quiz is closed for submissions.")
            stamp, responses = now(), []
            for qid, selected in answers.items():
                item = items[qid]
                response = dict(event_id=attempt_id + ":" + qid, attempt_id=attempt_id, student_pseudo_id=learner,
                                question_id=qid, question_version=item["question_version"], batch_id=attempt_id,
                                submitted_at=stamp, available_at=stamp,
                                status="omitted" if selected is None else "answered")
                if selected is not None:
                    response.update(display_index=selected, index_base=0)
                responses.append(response)
            db.execute("UPDATE attempt SET submitted_at=?, responses=? WHERE id=?",
                       (stamp, encode(responses), attempt_id))
        return stamp

    def close_and_release(self, token, assignment_id):
        with self._db(write=True) as db:
            self._actor(db, token, "instructor")
            self._assignment(db, assignment_id)
            db.execute("UPDATE assignment SET released_at=? WHERE id=? AND released_at IS NULL",
                       (now(), assignment_id))

    def participation(self, token, assignment_id):
        with self._db() as db:
            self._actor(db, token, "instructor")
            _, published = self._assignment(db, assignment_id)
            counts = db.execute("""
                SELECT COUNT(DISTINCT student_id),
                       COUNT(DISTINCT CASE WHEN submitted_at IS NOT NULL THEN student_id END)
                FROM attempt WHERE assignment_id=?
            """, (assignment_id,)).fetchone()
            return dict(enrolled=len(published["assignment"]["roster"]), delivered=counts[0], submitted=counts[1])

    def review_key(self, token, assignment_id, question_id, *, disputed, reason):
        if not clean(reason):
            raise ValueError("Record a reason for the key review.")
        with self._db(write=True) as db:
            reviewer = self._actor(db, token, "instructor")["id"]
            _, published = self._assignment(db, assignment_id)
            key = next((row for row in published["keys"] if row["question_id"] == question_id), None)
            if key is None:
                raise ValueError("Question does not belong to this assignment.")
            previous = db.execute("""SELECT version FROM key_review WHERE assignment_id=? AND question_id=?
                                     ORDER BY version DESC LIMIT 1""", (assignment_id, question_id)).fetchone()
            supersedes = previous["version"] if previous else key["key_version"]
            stamp = now()
            revision = {**key, "key_version": supersedes + 1, "supersedes": supersedes,
                        "recorded_at": stamp, "effective_at": stamp, "reviewer": reviewer,
                        "status": "disputed" if disputed else "approved", "reason": clean(reason)}
            db.execute("INSERT INTO key_review VALUES (?, ?, ?, ?)",
                       (assignment_id, question_id, revision["key_version"], encode(revision)))

    def instructor_answer_keys(self, token, assignment_id):
        with self._db() as db:
            self._actor(db, token, "instructor")
            _, published = self._assignment(db, assignment_id)
        option_ids = {key["question_id"]: key["correct_option_id"] for key in published["keys"]}
        return {
            item["question_id"]: next((option["text"] for option in item["options"]
                                       if option["option_id"] == option_ids.get(item["question_id"])), None)
            for item in published["items"]
        }

    def _bundle(self, db, assignment, *, as_of=None):
        classroom = self._class(db, assignment["class_id"])
        editions, deliveries, responses = [], [], []
        # All editions supply chronological first-exposure history within this class and lecture.
        for row in db.execute("""SELECT * FROM assignment WHERE class_id=? AND quiz_id=?
                                 ORDER BY version""",
                              (assignment["class_id"], assignment["quiz_id"])):
            published = json.loads(row["edition"])
            editions.append(published)
            for review in db.execute("SELECT review FROM key_review WHERE assignment_id=?", (row["id"],)):
                published["keys"].append(json.loads(review["review"]))
            for attempt in db.execute("SELECT delivery, responses FROM attempt WHERE assignment_id=?", (row["id"],)):
                deliveries.append(json.loads(attempt["delivery"]))
                if attempt["responses"]:
                    responses.extend(json.loads(attempt["responses"]))
        cutoff = now()
        if as_of is not None:
            published_at = json.loads(assignment["edition"])["assignment"]["assigned_at"]
            if not instant(published_at) <= instant(as_of) <= instant(cutoff):
                raise ValueError("Report cutoff must be between publication and the current time.")
            cutoff = as_of
        return envelope(classroom, editions, deliveries, responses, cutoff)

    def instructor_report(self, token, assignment_id, *, as_of=None):
        with self._db() as db:
            self._actor(db, token, "instructor")
            row, _ = self._assignment(db, assignment_id)
            bundle = self._bundle(db, row, as_of=as_of)
        report, _ = reports(bundle)
        positions = {(assignment["assignment_id"], item["question_id"], item["question_version"]): position
                     for assignment in bundle["assignments"]
                     for position, item in enumerate(assignment["items"])}
        report["questions"].sort(key=lambda row: (row["assignment_id"],
            positions[(row["assignment_id"], row["question_id"], row["question_version"])]))
        return report

    def student_report(self, token, assignment_id):
        with self._db() as db:
            learner = self._actor(db, token, "student")["id"]
            row, published = self._assignment(db, assignment_id, learner)
            if not row["released_at"]:
                return None
            completed = {attempt["id"] for attempt in db.execute("""
                SELECT id FROM attempt WHERE assignment_id=? AND student_id=? AND submitted_at IS NOT NULL
            """, (assignment_id, learner))}
            if not completed:
                return None
            bundle = self._bundle(db, row)
        report, context = reports(bundle, include_personal_history=True)
        return individual_report(report, context, published, learner, completed, bundle["keys"])

    def record_attendance(self, token, class_id, student_id, lecture_sha256, status):
        """Integration input for an authorized attendance system. No AI inference."""
        if not re.fullmatch(r"[0-9a-f]{64}", lecture_sha256) or status not in {"present", "absent"}:
            raise ValueError("Provide an exact lecture hash and a present or absent status.")
        with self._db(write=True) as db:
            self._actor(db, token, "instructor")
            if not db.execute("SELECT 1 FROM enrollment WHERE class_id=? AND student_id=?",
                              (class_id, student_id)).fetchone():
                raise ValueError("The student must be enrolled in that section.")
            db.execute(LECTURE_ATTENDANCE_SCHEMA)
            db.execute("""
                INSERT INTO lecture_attendance VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(class_id, student_id, lecture_sha256)
                DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at
            """, (class_id, student_id, lecture_sha256, status, now()))

    def catch_up_sections(self, token, lecture_sha256):
        with self._db() as db:
            student = self._actor(db, token, "student")["id"]
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='lecture_attendance'").fetchone():
                return []
            return [row["section"] for row in db.execute("""
                SELECT c.title || ' · ' || c.section AS section
                FROM lecture_attendance a JOIN classroom c ON c.id=a.class_id
                WHERE a.student_id=? AND a.lecture_sha256=? AND a.status='absent'
                ORDER BY c.title, c.section
            """, (student, lecture_sha256))]

    def record_teaching_decision(self, token, assignment_id, concept, action):
        concept = clean(concept)
        if action not in {"Re-explain next lecture", "Check understanding first", "No class-wide action"}:
            raise ValueError("Select a teaching action.")
        with self._db(write=True) as db:
            instructor = self._actor(db, token, "instructor")["id"]
            _, published = self._assignment(db, assignment_id)
            if concept not in {row["label"] for row in published["concepts"]}:
                raise ValueError("Select a concept from this quiz.")
            db.execute(TEACHING_DECISION_SCHEMA)
            db.execute("INSERT INTO teaching_decision VALUES (?, ?, ?, ?, ?, ?)",
                       (identifier("decision"), assignment_id, instructor, concept, action, now()))

    def teaching_decisions(self, token, assignment_id):
        with self._db() as db:
            instructor = self._actor(db, token, "instructor")["id"]
            self._assignment(db, assignment_id)
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='teaching_decision'").fetchone():
                return []
            return [dict(row) for row in db.execute("""
                SELECT concept, action, recorded_at FROM teaching_decision
                WHERE assignment_id=? AND instructor_id=? ORDER BY recorded_at DESC
            """, (assignment_id, instructor))]


if __name__ == "__main__":
    print("Save this local instructor access code somewhere private.")
    print(ClassroomQuizzes().initialize())
