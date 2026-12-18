"""SmartCampus study app. Run:  streamlit run app/streamlit_app.py
Opening the app makes no model calls; processing an upload and each feature request do."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from smartcampus.config import load_models, load_settings  # noqa: E402
from smartcampus.features import bank as quiz_bank  # noqa: E402
from smartcampus.features import quiz as quiz_feature  # noqa: E402
from smartcampus.features.explain import MODES, ExplanationSession, answer, quiz_followup_session  # noqa: E402
from smartcampus.checks import CITATION, SLIDE_ID, inline_citations  # noqa: E402
from smartcampus.features.summary import summarize  # noqa: E402
from smartcampus.ingest import RUNS_DIR  # noqa: E402
from smartcampus.lecture import Lecture  # noqa: E402
from smartcampus.llm import QuotaExceeded  # noqa: E402

st.set_page_config(page_title="SmartCampus", page_icon="🎓", layout="wide")
MODE_LABELS = {"direct": "Direct answer", "hint": "Hint", "socratic": "Socratic questions", "practice": "Practice"}


def cite(text: str) -> str:
    """[id:p4] -> [p. 4]; a grouped citation [id:p4, id:p5] -> [p. 4, 5]."""
    def pages(m):
        return "**[p. " + ", ".join(i.split(":p")[1] for i in SLIDE_ID.findall(m.group(0))) + "]**"
    return CITATION.sub(pages, text or "")


def cited_ids(text: str, extra: list[str] | None = None) -> list[str]:
    return list(dict.fromkeys(inline_citations(text) + (extra or [])))


def source_viewer(lecture: Lecture, ids: list[str], key: str) -> None:
    pages = lecture.pages(ids)
    if not pages:
        return
    with st.expander("View source slides"):
        choice = st.selectbox("Slide", pages, key=key, format_func=lambda p: f"Page {p['page']}: {p.get('title', '')[:60]}")
        if choice.get("image"):
            st.image(choice["image"], width="stretch")
        else:
            st.text(choice.get("text", ""))


# ---------------- sidebar ----------------
settings = load_settings()
with st.sidebar:
    st.title("🎓 SmartCampus")
    processed = {}  # lectures already ingested and described: opening one makes no model calls
    for doc in sorted((RUNS_DIR / "lectures").glob("*/document.json")):
        try:
            processed[doc.parent.name] = json.loads(doc.read_text(encoding="utf-8"))["name"]
        except (OSError, ValueError, KeyError):
            continue
    NEW = "⬆️ Upload a new lecture"
    picked = st.selectbox("Lecture", [NEW] + list(processed), index=1 if processed else 0,
                          format_func=lambda d: d if d == NEW else processed[d].rsplit(".", 1)[0])
    uploaded = st.file_uploader("Upload a lecture", type=["pdf", "pptx", "docx"]) if picked == NEW else None
    models = list(load_models())
    generator = st.selectbox("Writer model", models, index=models.index(settings["models"]["generator"])
                             if settings["models"]["generator"] in models else 0)
    version = st.radio("Prompt version", ["A", "B"], index=["A", "B"].index(settings["prompt_version"]), horizontal=True,
                       help="A = direct rules · B = evidence-first (quotes / outline / blueprint)")
    verify = st.toggle("Check answers against the slides", value=settings["verify"]["enabled"],
                       help="Runs the claim checker / quiz checks with a different model family (uses extra quota).")
settings["models"]["generator"] = generator
settings["prompt_version"] = version
settings["verify"]["enabled"] = verify

def reset_session(key, doc_id: str) -> None:
    st.session_state.update(upload_name=key, doc_id=doc_id, chat=ExplanationSession(), quiz=None,
                            quiz_result=None, followups={}, summary=None, bank_seen=set())


if picked != NEW:
    if st.session_state.get("upload_name") != picked:
        reset_session(picked, picked)
elif uploaded is None:
    st.title("What would you like to study?")
    st.write("Upload one lecture (PDF, PPTX or DOCX). Then choose **Explanation**, **Summary** or **Quiz**.")
    st.stop()
elif st.session_state.get("upload_name") != (uploaded.name, uploaded.size):
    with st.status("Preparing your lecture…", expanded=True) as status:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / uploaded.name
                path.write_bytes(uploaded.getvalue())
                lecture = Lecture.from_file(path, settings, uploaded.name, progress=status.write)
            status.write("Building the search index (first time only)…")
            lecture.retriever.index.collection
            status.update(label="Lecture ready", state="complete")
        except (ValueError, QuotaExceeded) as exc:
            status.update(label="Could not prepare the lecture", state="error")
            st.error(str(exc))
            st.stop()
    reset_session((uploaded.name, uploaded.size), lecture.doc_id)

lecture = Lecture.load(st.session_state.doc_id, settings)
with st.sidebar:
    st.caption(f"{lecture.name} · {lecture.document['page_count']} pages")
    for warning in lecture.document.get("warnings", []):
        st.warning(warning)

explain_tab, summary_tab, quiz_tab, slides_tab = st.tabs(["💬 Explanation", "📝 Summary", "✅ Quiz", "🖼️ Slides"])


def show_turn(turn: dict, key: str) -> None:
    with st.chat_message("user"):
        st.markdown(turn["message"])
        st.caption(MODE_LABELS[turn["mode"]])
    with st.chat_message("assistant"):
        if turn.get("output") is None:
            st.error(turn.get("error") or "No answer was returned.")
            return
        if turn["status"] in ("unreviewed", "unscored"):
            st.warning("Parts of this answer could not be confirmed against the slides. Check the cited pages.")
        st.markdown(cite(turn["output"]["answer"]))
        if turn["output"].get("follow_up"):
            st.caption("Next you could ask: " + turn["output"]["follow_up"])
        source_viewer(lecture, cited_ids(turn["output"]["answer"], turn["output"].get("citations")), key)


def chat_box(session: ExplanationSession, key: str) -> None:
    for i, turn in enumerate(session.turns):
        show_turn(turn, f"{key}_src_{i}")
    with st.form(f"{key}_form", clear_on_submit=True):
        message = st.text_area("Your question", height=90, key=f"{key}_text",
                               placeholder="Ask about the lecture. You can ask several questions at once.")
        mode = st.selectbox("Teaching mode", MODES, format_func=MODE_LABELS.get, key=f"{key}_mode")
        send = st.form_submit_button("Ask", type="primary")
    if send and message.strip():
        try:
            with st.spinner("Finding the relevant slides and writing an answer…"):
                answer(lecture, session, message.strip(), mode, version)
        except QuotaExceeded as exc:
            st.error(f"Daily quota reached for a model: {exc}")
        st.rerun()


with explain_tab:
    st.subheader("Ask about this lecture")
    chat_box(st.session_state.chat, "chat")
    if st.button("Start a new conversation"):
        st.session_state.chat = ExplanationSession()
        st.rerun()

with summary_tab:
    st.subheader("Lecture summary")
    if st.button("Create summary", type="primary"):
        try:
            with st.spinner("Summarizing the whole lecture…"):
                st.session_state.summary = summarize(lecture, version)
        except QuotaExceeded as exc:
            st.error(str(exc))
    record = st.session_state.summary
    if record:
        if record.get("output") is None:
            st.error(record["generation"]["error"])
        else:
            if record["status"] in ("unreviewed", "unscored"):
                st.warning("Some statements could not be confirmed against the slides; they are marked for review.")
            st.markdown(cite(record["output"]["body"]))
            for u in record["output"].get("uncertainties", []):
                st.info(u)
            source_viewer(lecture, cited_ids(record["output"]["body"], record["output"]["citations"]), "summary_src")
            st.download_button("Download summary", record["output"]["body"], "summary.md", "text/markdown")

with quiz_tab:
    st.subheader("Check your understanding")
    bank_state = quiz_bank.status(lecture, version)
    if bank_state["ready"]:
        st.caption(f"Question bank: {bank_state['served']} checked questions ready, so quizzes are instant."
                   + ("" if bank_state["complete"] else " (Still being built: more will be added.)"))
    elif bank_state["exists"] and bank_state["stale"]:
        st.warning("The lecture, prompt version or model changed since the question bank was built. "
                   "Rebuild it, or quizzes will be written and checked on demand (several minutes).")
    else:
        st.info("No question bank yet: each quiz is written and checked on demand, which can take several "
                "minutes. Prepare the bank once to make every quiz instant.")
    if not bank_state["ready"] or not bank_state["complete"]:
        label = "Continue building the question bank" if bank_state["exists"] and not bank_state["stale"] \
            else "Prepare quiz bank"
        if st.button(label, help="Writes and checks about one question per content slide (uses model quota "
                                 "once per lecture). If a daily limit is reached, press again later to continue."):
            with st.status("Building the question bank…", expanded=True) as box:
                result = quiz_bank.build(lecture, version, progress=box.write)
                box.update(label="Paused: daily limit reached" if result["stopped"] else "Question bank ready",
                           state="error" if result["stopped"] else "complete")
            st.rerun()
    n = st.number_input("Number of questions", 3, 30, settings["quiz"]["default_questions"])
    topic = st.text_input("Topic (optional)", placeholder="Leave empty to cover the whole lecture")
    if st.button("Create quiz", type="primary"):
        try:
            if bank_state["ready"]:
                seen = st.session_state.setdefault("bank_seen", set())
                quiz = quiz_bank.draw(lecture, int(n), topic or None, exclude=seen)
                st.session_state.bank_seen |= set(quiz["bank_item_ids"])
            else:
                with st.spinner("Writing and checking questions…"):
                    quiz = quiz_feature.generate(lecture, int(n), version, topic or None)
            st.session_state.quiz = quiz
            st.session_state.quiz_result, st.session_state.followups = None, {}
        except QuotaExceeded as exc:
            st.error(str(exc))
    quiz = st.session_state.quiz
    if quiz:
        if quiz.get("source") == "bank":
            if len(quiz["questions"]) < quiz["requested"]:
                st.info(f"Only {quiz['available']} checked question(s) are available"
                        f"{' for this topic' if quiz['topic'] else ''}; your quiz has {len(quiz['questions'])}.")
            if quiz["repeats"]:
                st.info(f"You have seen every question in the bank; {quiz['repeats']} question(s) are repeats.")
        if quiz["withheld"]:
            st.info(f"{len(quiz['withheld'])} question(s) did not pass the checks and were left out.")
        if not quiz["questions"]:
            st.warning("No question passed the checks. Try again or choose another topic.")
        elif st.session_state.quiz_result is None:
            with st.form(f"quiz_{quiz['quiz_id']}"):
                answers = []
                for q in quiz_feature.student_view(quiz):  # no keys in the form
                    st.markdown(f"**{q['number']}. {q['stem']}**")
                    answers.append(st.radio(f"q{q['number']}", range(4), index=None, label_visibility="collapsed",
                                            format_func=lambda i, q=q: f"{'ABCD'[i]}. {q['options'][i]}",
                                            key=f"{quiz['quiz_id']}_{q['number']}"))
                if st.form_submit_button("Submit quiz", type="primary"):
                    try:
                        st.session_state.quiz_answers = answers
                        st.session_state.quiz_result = quiz_feature.grade(quiz, answers)
                        st.rerun()
                    except ValueError as exc:
                        st.warning(str(exc))
        else:
            result = st.session_state.quiz_result
            st.success(f"Your score: {result['score']} / {result['total']}")
            for item, q in zip(result["items"], quiz["questions"]):
                label = "✅ Correct" if item["correct"] else "❌ Wrong"
                with st.expander(f"{item['number']}. {label} — {q['stem'][:80]}"):
                    st.write(f"Your answer: {'ABCD'[item['chosen']]}. {q['options'][item['chosen']]}")
                    st.write(f"Correct answer: {'ABCD'[item['answer_index']]}. {item['correct_option']}")
                    if item["why_your_choice_is_wrong"]:
                        st.markdown("**Why your choice is wrong:** " + cite(item["why_your_choice_is_wrong"]))
                    st.markdown("**Explanation:** " + cite(item["explanation"]))
                    source_viewer(lecture, item["citations"], f"quiz_src_{item['number']}")
                    key = f"followup_{item['number']}"
                    if key not in st.session_state.followups and st.button("Ask about this question", key=key + "_btn"):
                        st.session_state.followups[key] = quiz_followup_session(q, item["chosen"])
                        st.rerun()
                    if key in st.session_state.followups:
                        chat_box(st.session_state.followups[key], key)
            if st.button("Retake with new answer order"):
                quiz_feature._balance_positions([{"question": q} for q in quiz["questions"]],
                                                seed=hash(quiz["quiz_id"] + str(len(st.session_state.followups))) % 10_000)
                st.session_state.quiz_result, st.session_state.followups = None, {}
                st.rerun()

with slides_tab:
    number = st.number_input("Page", 1, lecture.document["page_count"], 1)
    page = lecture.document["pages"][int(number) - 1]
    left, right = st.columns([3, 2])
    with left:
        if page.get("image"):
            st.image(page["image"], width="stretch")
    with right:
        st.caption(f"{page.get('section', '')} · {page.get('slide_type', '')}")
        st.text(page.get("text") or "(no extractable text)")
        for table in page.get("tables", []):
            st.markdown(table)
        if page.get("description"):
            with st.expander("AI description of the slide image"):
                st.markdown(page["description"]["description"])
                if page["description"].get("transcription"):
                    st.markdown(page["description"]["transcription"])
