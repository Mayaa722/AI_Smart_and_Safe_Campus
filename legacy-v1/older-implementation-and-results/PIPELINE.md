# How the earlier education module worked

The earlier prototype was a local Windows Streamlit app. A learner could study one uploaded lecture at a time, see the original source pages, ask the tutor for help and take a personal practice quiz. A lecturer had a separate classroom workflow for creating or editing questions, publishing a quiz, reviewing results and releasing feedback.

```mermaid
flowchart TD
    Upload["Lecture upload in Streamlit"] --> Prep["Extract text and render physical pages"]
    Prep --> Notes["Generate page notes with Gemini and save checkpoints"]
    Notes --> Materials["Source-ordered summary, study guide and quiz drafts"]
    Notes --> Index["Build page-linked search chunks"]
    Index --> Lexical["Default search: BM25 and character TF-IDF with rank fusion"]
    Index -.-> Candidate["Experimental search: BGE and Chroma, hybrid fusion, optional reranker"]
    Question["Student question and follow-up context"] --> Plan["Detect page references, formulas and named examples"]
    Lexical --> Plan
    Candidate -.-> Plan
    Plan --> Evidence["Select original text and matching page images"]
    Evidence --> Answer["Generate a cited Gemini tutor response"]
    Materials --> Practice["Personal practice and reviewed learning materials"]
    Materials --> Review["Lecturer edits, reviews and publishes classroom quiz"]
    Review --> Attempt["Student submits an attempt"]
    Attempt --> Grade["Grade and release feedback"]
    Grade --> Analytics["Class misconceptions and private instructor follow-up"]
```

## Main components

| Stage | How it worked | Source |
| --- | --- | --- |
| Upload and recovery | Document extraction kept text, page numbers and rendered images. The worker saved reusable outputs after accepted processing stages and tracked pacing, budget and provider errors. | [Upload](source/lecture_upload.py), [worker](source/lecture_worker.py), [workflow](source/lecture_workflow.py), [pacing](source/request_pacing.py), [recovery](source/request_recovery.py) |
| Study materials | Gemini 3.5 Flash-Lite was the serving model. The summary-first workflow used accepted page notes for an overview, then built source-ordered guide chapters and a quiz draft. Read and review status were tracked separately. | [Summary](source/lecture_summary.py), [study guide](source/comprehensive_guide.py), [quiz generation](source/lecture_quiz.py) |
| Tutor evidence | The default search fused BM25 and character n-gram TF-IDF and returned physical pages. The tutor also handled explicit page and caption references and carried follow-up context. It passed selected original page text and relevant images into the cited answer. | [Tutor core](source/tutor_core.py), [workflow](source/lecture_workflow.py) |
| Retrieval experiments | English BGE-small embeddings in a local Chroma cosine index, dense/lexical page fusion and optional MiniLM cross-encoder reranking were tested as alternatives. The serving prototype retained its lexical default. | [Semantic retrieval](source/semantic_retrieval.py) |
| Classroom and analytics | Instructor review and publication governed what students could see for classroom quizzes. The app graded attempts, released feedback and identified common misconceptions or individual cases for instructor follow-up. Personal practice was a separate student flow. | [Streamlit](source/streamlit_app.py), [classroom workflow](source/classroom_quizzes.py), [analytics](source/quiz_analytics.py) |

The later legacy UI used Quick/Direct Answer, Deep Understanding and Exam Coach. Earlier experiment records can use direct, hint or Socratic labels. Preserve the mode labels from the specific run when describing results.

The later Maya pipeline used a different shared retrieval stack and a frozen three-writer experiment. Keep that comparison separate from this earlier Streamlit implementation and its Gemini, Groq and Qwen work.
