"""PostgreSQL-only integration regressions using the project disposable database fixture."""
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import inspect,select,text

from app.database import SessionLocal
from app.education import student,lectures
from app.education.models import AnswerKey,Enrollment,Lecture,LectureMaterial
from tests.test_education import (campus, fake_ai, search, ready, published, quiz,
                                  make_content, PROF, STUD)


def test_education_schema(db):
    assert db.bind.dialect.name == "postgresql"
    inspector=inspect(db.bind)
    names=inspector.get_table_names(schema="education")
    assert len(names)==17
    for name in names:
        tab=Lecture.metadata.tables["education."+name]
        assert {c["name"] for c in inspector.get_columns(name,schema="education")}==set(tab.c.keys())
        actual={(tuple(f["constrained_columns"]),f["referred_table"],tuple(f["referred_columns"]))
                for f in inspector.get_foreign_keys(name,schema="education")}
        assert actual=={(tuple(c.column_keys),c.referred_table.name,tuple(e.column.name for e in c.elements))
                        for c in tab.foreign_key_constraints}
        unique={tuple(u["column_names"]) for u in inspector.get_unique_constraints(name,schema="education")}
        assert all(tuple(c.columns.keys()) in unique for c in tab.constraints if type(c).__name__=="UniqueConstraint")
        indexes={i["name"] for i in inspector.get_indexes(name,schema="education")}
        assert {ix.name for ix in tab.indexes} <= indexes


def paired(fn):
    barrier=threading.Barrier(2)
    def worker():
        with SessionLocal() as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            barrier.wait(10)
            return fn(db)
    with ThreadPoolExecutor(2) as pool:
        return [f.result(30) for f in [pool.submit(worker),pool.submit(worker)]]


def test_concurrent_starts_and_submissions(quiz,db):
    sid,qid=quiz.student.user.user_id,uuid.UUID(quiz.quiz_id)
    ids=paired(lambda conn:student.start_attempt(conn,sid,qid).attempt_id)
    assert ids[0]==ids[1]
    answers={q.question_id:db.get(AnswerKey,q.question_id).correct_option_id for q in student.my_quiz(db,sid,qid).questions}
    def submit(conn):
        try:
            student.submit(conn,sid,ids[0],answers)
            return 200
        except lectures.Refused as e:
            return e.status_code
    assert sorted(paired(submit))==[200,409]


def test_revocation_before_worker(published,db):
    who=published.student.user.user_id
    sid=published.student.post(f"{STUD}/lectures/{published.lecture_id}/tutor",{})["session_id"]
    db.scalar(select(Enrollment)).status="DROPPED"
    db.commit()
    with pytest.raises(lectures.Refused):
        student._new_quiz(who,uuid.UUID(published.material_id),3,None,lambda _:None)
    with pytest.raises(lectures.Refused):
        student._ask(uuid.UUID(sid),uuid.UUID(published.material_id),"test",None,None,lambda _:None)


def test_replacement_blocks_pending_publication(ready,db):
    c=ready.professor
    cid=c.done(make_content(c,ready.lecture_id))["content_id"]
    c.post(f"{PROF}/content/{cid}/approve")
    who=c.user.user_id
    lid=uuid.UUID(ready.lecture_id)
    db.get(Lecture,lid,with_for_update=True)
    db.add(LectureMaterial(material_id=uuid.uuid4(),lecture_id=lid,uploaded_by=who,file_name="replacement.pdf",
                           storage_uri="new_123456abcdef.pdf",media_type="application/pdf",size_bytes=100,
                           status="UPLOADED",uploaded_at=lectures.now()))
    db.flush()
    started=threading.Event()
    def publish():
        with SessionLocal() as conn:
            started.set()
            with pytest.raises(lectures.Refused):
                lectures.review(conn,who,uuid.UUID(cid),"publish")
    with ThreadPoolExecutor(1) as pool:
        pending=pool.submit(publish)
        assert started.wait(10)
        db.commit()
        pending.result(30)
    assert c.get(f"{PROF}/content/{cid}")["status"]=="APPROVED"


def test_parallel_file_saves_preserve_publication(published, db):
    import io
    from fastapi import UploadFile
    from tests.test_education import open_file, pdf_bytes
    prof = published.professor.user.user_id
    lid = uuid.UUID(published.lecture_id)
    data = pdf_bytes()
    def upload(conn):
        f = UploadFile(file=io.BytesIO(data), filename="new.pdf")
        return lectures.save_file(conn, prof, lid, f).material_id
    ids = paired(upload)
    assert len(set(ids)) == 2
    assert lectures.newest_ready(db, lid) is None
    for mid in ids:
        assert lectures.file_path(db.get(LectureMaterial, mid)).read_bytes() == data
        open_file(published.student, str(mid), 404)
    assert open_file(published.student, published.material_id).content.startswith(b"%PDF")


def test_rollback_keeps_enrollment(published, db):
    sid = published.student.user.user_id
    lid = uuid.UUID(published.lecture_id)
    with SessionLocal() as conn:
        conn.scalar(select(Enrollment).where(Enrollment.student_id == sid)).status = "DROPPED"
        conn.flush()
        with pytest.raises(lectures.Refused):
            student.open_lecture(conn, sid, lid)
        conn.rollback()
        student.open_lecture(conn, sid, lid)


def test_student_gets_clean_docx(campus):
    import io
    import docx
    from tests.test_education import open_file, publish, upload, SLIDES
    from tests.test_education_sharing import all_text
    word = docx.Document()
    for title, text in SLIDES:
        word.add_heading(title)
        run = word.add_paragraph().add_run(text)
    word.add_paragraph("النتيجة x² + y²")
    word.add_comment(run, text="SECRET-NOTE", author="SECRET-OWNER")
    word.core_properties.author = "SECRET-OWNER"
    payload = io.BytesIO()
    word.save(payload)
    c = campus.professor
    mid = c.done(upload(c, campus.lecture_id, payload.getvalue(), "course.docx"))["material_id"]
    publish(c, c.done(make_content(c, campus.lecture_id))["content_id"])
    text = all_text(open_file(campus.student, mid).content)
    assert "SECRET-" not in text and "النتيجة" in text

