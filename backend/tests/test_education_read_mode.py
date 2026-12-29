"""Read mode (a question about a selected part of a text) and the professor's own tutor."""
from tests.test_education import (PROF, STUD, campus, fake_ai, make_content, publish, published,  # noqa: F401
                                  ready, search)


def explain_prompt(fake_ai):  # noqa: F811
    kinds = [kind for kind, _ in fake_ai.calls]
    return next((user for kind, user in reversed(fake_ai.calls) if kind == "explain"), str(kinds))


def published_text(campus):  # noqa: F811
    return campus.student.get(f"{STUD}/lectures/{campus.lecture_id}")


def first_words(text, n=6):
    return " ".join(text.split()[:n])


def summary(campus):  # noqa: F811
    lecture = published_text(campus)
    item = next(c for c in lecture["content"] if c["content_id"] == campus.content_id)
    return item


def student_chat(campus):  # noqa: F811
    return campus.student.post(f"{STUD}/lectures/{campus.lecture_id}/tutor", {}, 201)["session_id"]


# ---------- read mode ----------

def test_a_selected_part_goes_to_the_tutor_and_is_saved(published, fake_ai):  # noqa: F811
    part = first_words(summary(published)["text"])
    session_id = student_chat(published)
    answer = published.student.post(f"{STUD}/tutor/{session_id}/messages",
                                    {"text": "What does TCP guarantee?",
                                     "quote": {"text": part, "content_id": published.content_id}}, 202)
    result = published.student.done(answer)
    assert result["message"]["quote"]["kind"] == "SUMMARY"
    assert "Networks move data" in explain_prompt(fake_ai) and "What does TCP guarantee?" in explain_prompt(fake_ai)
    chat = published.student.get(f"{STUD}/tutor/{session_id}")["messages"]
    assert chat[0]["quote"]["text"] == part and chat[0]["text"] == "What does TCP guarantee?"
    assert chat[0]["quote"]["content_id"] == published.content_id


def test_the_slides_of_a_selected_part_come_from_the_server(published, fake_ai):  # noqa: F811
    item = summary(published)
    session_id = student_chat(published)
    result = published.student.done(published.student.post(
        f"{STUD}/tutor/{session_id}/messages",
        {"text": "Why does TCP guarantee order?", "quote": {"text": first_words(item["text"]), "content_id": published.content_id}}, 202))
    assert result["message"]["quote"]["slides"] == item["slides"]


def test_text_that_is_not_in_the_source_is_refused(published, fake_ai):  # noqa: F811
    session_id = student_chat(published)
    published.student.post(f"{STUD}/tutor/{session_id}/messages",
                           {"text": "Why does TCP guarantee order?", "quote": {"text": "volcanoes erupt every tuesday in cairo",
                                                      "content_id": published.content_id}}, 409)


def test_a_draft_can_not_be_quoted_by_a_student(ready, fake_ai):  # noqa: F811
    published_id = ready.professor.done(make_content(ready.professor, ready.lecture_id))["content_id"]
    publish(ready.professor, published_id)
    draft = ready.professor.done(make_content(ready.professor, ready.lecture_id, "EXPLANATION", "TCP"))
    text = ready.professor.get(f"{PROF}/content/{draft['content_id']}")["text"]
    session_id = student_chat(ready)
    ready.student.post(f"{STUD}/tutor/{session_id}/messages",
                       {"text": "Why does TCP guarantee order?", "quote": {"text": first_words(text), "content_id": draft["content_id"]}}, 404)


def test_a_part_of_a_tutor_answer_in_the_same_chat(published, fake_ai):  # noqa: F811
    session_id = student_chat(published)
    first = published.student.done(published.student.post(f"{STUD}/tutor/{session_id}/messages",
                                                           {"text": "What does TCP guarantee?"}, 202))
    part = first_words(first["message"]["text"], 4)
    result = published.student.done(published.student.post(
        f"{STUD}/tutor/{session_id}/messages",
        {"text": "What does TCP guarantee here?", "quote": {"text": part, "message_id": first["message"]["message_id"]}}, 202))
    assert result["message"]["quote"]["kind"] == "ANSWER"
    # an answer from another chat is refused
    other = student_chat(published)
    published.student.post(f"{STUD}/tutor/{other}/messages",
                           {"text": "What does TCP guarantee here?", "quote": {"text": part, "message_id": first["message"]["message_id"]}},
                           404)


def test_a_quote_needs_exactly_one_source(published, fake_ai):  # noqa: F811
    session_id = student_chat(published)
    published.student.post(f"{STUD}/tutor/{session_id}/messages", {"text": "Why does TCP guarantee order?", "quote": {"text": "TCP"}}, 422)


# ---------- the professor's tutor ----------

def test_a_professor_asks_about_a_draft(ready, fake_ai):  # noqa: F811
    draft = ready.professor.done(make_content(ready.professor, ready.lecture_id))
    text = ready.professor.get(f"{PROF}/content/{draft['content_id']}")["text"]
    session_id = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/tutor", code=201)["session_id"]
    result = ready.professor.done(ready.professor.post(
        f"{PROF}/tutor/{session_id}/messages",
        {"text": "What does TCP guarantee?", "quote": {"text": first_words(text), "content_id": draft["content_id"]}}, 202))
    assert result["message"]["sender"] == "TUTOR"
    chat = ready.professor.get(f"{PROF}/tutor/{session_id}")
    assert [m["sender"] for m in chat["messages"]] == ["PROFESSOR", "TUTOR"] and chat["mode"] == "DIRECT"
    assert len(ready.professor.get(f"{PROF}/lectures/{ready.lecture_id}/tutor")) == 1


def test_the_professor_tutor_is_only_for_their_own_courses(ready, fake_ai):  # noqa: F811
    ready.other_professor.post(f"{PROF}/lectures/{ready.lecture_id}/tutor", code=404)
    session_id = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/tutor", code=201)["session_id"]
    ready.other_professor.get(f"{PROF}/tutor/{session_id}", 404)
    ready.other_professor.post(f"{PROF}/tutor/{session_id}/messages", {"text": "Hi"}, 404)
    ready.other_professor.delete(f"{PROF}/tutor/{session_id}", 404)
    # students can't open it, not even through the student routes
    ready.student.get(f"{STUD}/tutor/{session_id}", 404)
    ready.student.post(f"{PROF}/lectures/{ready.lecture_id}/tutor", code=403)


def test_a_student_chat_is_not_the_professors(published, fake_ai):  # noqa: F811
    session_id = student_chat(published)
    published.professor.get(f"{PROF}/tutor/{session_id}", 404)


def test_the_professor_tutor_needs_a_ready_file(campus, fake_ai):  # noqa: F811
    session_id = campus.professor.post(f"{PROF}/lectures/{campus.lecture_id}/tutor", code=201)["session_id"]
    campus.professor.post(f"{PROF}/tutor/{session_id}/messages", {"text": "Hi"}, 409)


def test_a_professor_deletes_their_chat(ready, fake_ai):  # noqa: F811
    session_id = ready.professor.post(f"{PROF}/lectures/{ready.lecture_id}/tutor", code=201)["session_id"]
    ready.professor.delete(f"{PROF}/tutor/{session_id}")
    ready.professor.get(f"{PROF}/tutor/{session_id}", 404)


# ---------- the lecture page's "Open the file" ----------

def test_a_professor_opens_their_own_file(ready):  # noqa: F811
    response = ready.professor.client.get(f"{PROF}/materials/{ready.material_id}/file", headers=ready.professor.headers)
    assert response.status_code == 200 and response.content.startswith(b"%PDF")
    other = ready.other_professor.client.get(f"{PROF}/materials/{ready.material_id}/file", headers=ready.other_professor.headers)
    assert other.status_code == 404
