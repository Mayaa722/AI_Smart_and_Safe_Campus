# Education benchmark v3

Run all commands from **benchmark/** on the benchmarking branch. The [backend](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/tree/Mohamed_Montasser) is maintained separately.

Compare Gemini, GPT-6 Luna and Claude Haiku on seven lectures with both prompts. The same saved evidence, local advisory checker and Nemotron judge apply to every writer. Start with the offline setup. The paid pilot is pending.

## Windows setup

Use Python 3.12 and PowerShell. If you already have a private .env, place it in this folder before setup. Keep old evidence and journals separate from this new path.

~~~powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/Scripts/python.exe -m pip install -r requirements.txt
./Start-Campus.ps1 setup
.venv/Scripts/python.exe -m smartcampus.hhem
.venv/Scripts/python.exe -m pytest -q tests
./Start-Campus.ps1 app
~~~

Open http://127.0.0.1:8512 and choose a saved lecture. Setup creates a private .env if missing, restores all seven indexes and checks the evidence without sending requests. On first search the two local BGE models download from Hugging Face unless already cached. To run without PowerShell, use the environment's Python with these modules.

~~~text
python -m smartcampus.evaluation.assets
python -m smartcampus.evaluation.benchmark --lecture all
python -m streamlit run app/streamlit_app.py --server.address 127.0.0.1 --server.port 8512
~~~

## What this branch runs

The app starts on A. The benchmark runs both A and B per selected writer with separate records, the same frozen evidence and shared search. A always runs first, so raw timing may include warm-up effects.

Python checks structure and citations. The offline Vectara HHEM-2.1-Open CPU model (DeBERTa remains available for comparison) checks single-source text lines against cited slide text. It cannot validate diagrams, mathematical reasoning or solve quizzes. The Streamlit toggle controls this advisory review. Newly generated practice questions have unverified keys. Existing checked banks remain readable but new verified bank creation is paused. No local prediction triggers a rewrite or changes grading.

Install the pinned model above before writing. Weights are private to the machine. During the write stage the journal stores advisory results under local/ beside original writer/ records. Missing or ambiguous citations require review. Keep the old experiment folder separate when changing code because the manifest checks the source fingerprint.

[Local checker comparison](docs/checker-comparison.csv) covers 21 supported and 21 deliberately incorrect claims. Vectara cleared 12 supported claims and one incorrect claim. DeBERTa cleared nine supported and two incorrect claims. Both deferred all six calculus cases. This small development sample does not establish general superiority.

## Where to look

| Path | Purpose |
|---|---|
| config/models.json | Only the three writers shown in Streamlit. Each has a provider, model ID, key variable and limits. |
| config/app.json | App defaults and legacy role names. Groq dispatch is blocked even with a key. |
| config/benchmark.json | Research writers, Gemini query preparation, paid Nemotron, disabled Qwen profile, price assumptions and limits. |
| config/settings.json | Shared retrieval, chunking and generation settings. |
| data/lectures and data/testsets | Seven original PDFs and evaluation questions. |
| data/evidence | One portable archive per lecture with descriptions, images and matching vectors. No provider logs. |
| prompts and smartcampus/features | Prompts A and B, tutor, summaries and quiz generation. |
| smartcampus/evaluation | Controlled stages, offline checks, metrics and request journal. |
| runs | Local only. Keep outputs, indexes and billing records private. |

The Streamlit app and controlled benchmark have separate roles and billing paths. Selecting a writer in the app does not change the study. The app can use paid writer credits outside the benchmark limits. For the study use the benchmark commands below.

## What to check before spending

The offline check lists missing key names. Fill in .env locally. GEMINI_API_KEY rewrites questions and runs the Gemini writer. OPENAI_API_KEY and ANTHROPIC_API_KEY run Luna and Haiku. BENCHMARK_JUDGE_KEY is one restricted OpenRouter key used only by Nemotron across all writers. No Groq key is needed. Set account spending controls. Never send keys in chat.

The benchmark pins Darkbloom on OpenRouter, disables fallback and caps routing at $0.06 input and $0.35 output per million tokens. Verify structured outputs, the served host, reasoning usage and receipts in the pilot. The program estimates spend before dispatch and pauses on missing usage, uncertain transport or limits. Provider invoices remain authoritative. Other apps and machines do not share this journal. Use one machine and one worker. Keep the same settings, prompts, paths and evidence throughout.

## Three writer options

Run these offline checks from this folder. Each launcher selects one writer and uses the same benchmark code. The controls cover seven lectures × three writers × two prompts, giving 42 lecture and prompt runs across all writers.

~~~powershell
./Gemini.ps1 -Lecture all
./Claude.ps1 -Lecture all
./OpenAI.ps1 -Lecture all
~~~

## Pilot only after funding and authorization

These commands send lecture content to providers and can spend money. Both prompts run automatically. Start with Data Analysis. Change the launcher name for the other writers. Add `-Lecture all` to each stage only after reviewing the pilot.

~~~powershell
./Claude.ps1 -Stage write -Live
./Claude.ps1 -Stage judge -Live
~~~

Use one workspace and one worker. Rerun the same command to resume after quota recovery. For unknown outcomes reconcile the provider receipt first. The v3 journal in `runs/v3/controlled` stores requests and first answers. Each lecture and writer has separate `A-judge.json` and `B-judge.json` results. Retain older journals separately. Prior spend is outside this new journal's limits.

## Evidence and limitations

The seven slide sets match the PDF hashes. Existing visual descriptions are reused exactly. Setup verifies the saved slide and chunk fingerprints and the vector checksum before loading each index. The pinned snapshot explicitly records 15 page warnings in config/evidence_v2.json, including uneven table rows on Big Data pages 50 and 68. Check these against the slides. New or changed data is outside this exception.

Nemotron checks factual support (C1), coverage (C2), and tutor behaviour (C5). For quizzes it first answers without seeing the key (C3), then reviews the item, explanation and distractors with the key (C4). Both checks must pass. Qwen is retained behind `second_solver_enabled: false`. The solve stage is disabled.

The new `single_judge_pass_per_requested` score counts passing items divided by all requested items, including missing questions in the denominator. An evaluator failure leaves the score incomplete. This measures agreement with one judge. A shared mistake can escape both checks. Audit a sample against the slides, especially disagreements and diagram questions. Keep historical two-solver scores separate. Changing the evaluation protocol does not change first-pass generation.

Maya's upload includes summaries and quizzes but lacks paired V1 tutor records and individual judge labels. The extra 96 historical checks are budgeted separately and are not launched here. Obtain the matched records before comparing V1 and V2. Do not pool the two versions.
