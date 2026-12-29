# Final education pipeline handoff

## Pull the branch

The quickest setup is a fresh clone. These Git commands work on Windows, macOS and Linux.

```sh
git clone --single-branch --branch final-education-module-pipeline https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git smart-campus-education
cd smart-campus-education/benchmark
```

In an existing clone, save current work, run `git fetch origin final-education-module-pipeline`, then run `git switch --track origin/final-education-module-pipeline` the first time. For later updates run `git pull --ff-only origin final-education-module-pipeline` from that branch.

## Run the standalone app and tests

Use Python 3.12. Create an environment with `python -m venv .venv`. On Windows activate it with `./.venv/Scripts/Activate.ps1`. On macOS/Linux use `source .venv/bin/activate`. Then run:

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app/streamlit_app.py --server.address 127.0.0.1 --server.port 8512
```

Open [the local app](http://127.0.0.1:8512). Tests use fictional PDFs, fixture vectors and mocked model clients. For live operations, copy `.env.example` to a private `.env` and fill only the relevant keys. `OPENAI_API_KEY` is for GPT-6 Luna. `GEMINI_API_KEY` is for visual descriptions and query preparation. Local inference assets may download on first use. The standalone app uses deterministic release checks and optional local advisory review. Hosted quiz evaluation remains a separate research workflow. Provider calls for a future live demo should use an authorized lecture and account.

## Connect it to the team's own backend

Use `smartcampus.config.load_settings()` to load the release defaults. Carry the model roles and the separate quiz settings from `config/app.json` into the host application's equivalent configuration. Install the same Python dependencies and include `prompts/` and `config/` with the package. Point `SMARTCAMPUS_RUNS` at a private, writable application data directory. Use a fresh runtime directory when switching releases so you can keep existing outputs and banks for review.

| Task | Pipeline entry point | Release behavior |
| --- | --- | --- |
| Ingest a lecture | `Lecture.from_file(path, settings)` | Extracts and renders the lecture and prepares descriptions. `describe=False` performs local ingestion only. |
| Tutor | `features.explain.answer(lecture, session, message, mode, verify=False)` | Luna and Prompt A. Keep one `ExplanationSession` per user and lecture. |
| Summary | `features.summary.summarize(lecture, verify=False)` | Luna and Prompt A. |
| Quiz draft | `features.quiz.generate(lecture, n=8, topic=None, verify=False)` | Luna and Prompt B. Invalid choice mappings are withheld by code. |
| Quiz display and grading | `features.quiz.student_view(quiz)` and `features.quiz.grade(quiz, answers)` | Keep the complete quiz record server-side. Deliver keys and explanations only at the appropriate feedback step. Answers are zero-based option positions. |

Use the host application's authentication, course membership, publication and feedback controls. The integration owner should rehearse professor upload and approval, student access to the matching lecture, source links, tutor and summary requests, quiz submission and released feedback with fictional accounts and saved or mocked content. Live quiz generation produces drafts for review.

## Quiz contract and verification

The writer sends four ordered options (A–D), a zero-based `answer_index`, a separate correct-answer `explanation`, and three `distractor_rationales` objects. Each object contains a `choice_id` and its own `explanation`. The schema enforces count and shape, and Python checks that the IDs are exactly the wrong options. The adapter sorts the validated rationales into the existing internal grading order. It also applies the contract to the existing repair and replacement paths. Option reshuffling preserves the key and feedback mapping. Earlier question banks are marked stale when the quiz format changes.

Windows verification used Python 3.12 and the offline pytest suite. All **112 tests passed**, including checks for extra entries, duplicate IDs, invalid IDs, a rationale attached to the correct choice, release prompt selection, and wrong-answer feedback after shuffling. The saved Luna audit found **50** older questions with four plain explanations and **0** whose four explanations all carried explicit, unique choice prefixes. The audit approved **0 automatic repairs**. Those items require editorial review. No new provider generation or judging was used in the release verification. A fresh, small live integration check can confirm model adherence and question quality when the team next budgets for it.
