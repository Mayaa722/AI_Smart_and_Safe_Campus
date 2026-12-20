# Smart Campus | Education benchmark v2.1 | 20 December 2026

**Current team baseline for research: Abdullah v2.1. Offline tested. Paid pilot pending.**

- Run the seven-lecture comparison here. Use the same commit, evidence, machine and journal for all writers and both prompts. Do not reuse a v2.0 journal with changed settings.
- For FastAPI, database, login and publication use [Montasser’s backend](https://github.com/Mayaa722/AI_Smart_and_Safe_Campus/tree/62118e46dcd8ee6052a5850cbbeaf2c078ac2f2d). This is a separate integration. Its defaults differ. Validate the winning configuration there before deployment.
- New in v2.1: Qwen3.8 27B solves quizzes on OpenRouter through Tenstorrent. Nemotron and Qwen share a $5 estimated guard per journal. Set a dedicated $5 key limit too. The local guard cannot cover other journals or external spending.
- Check host receipts, structured replies, missing scores and costs on Data Analysis first. Pause on truncation or a failed route. No automatic provider substitution. The 30–40 lecture budget is a projection with one winning prompt and writer and a proposed 20% review sample, not a supported benchmark command.

One clone includes the Streamlit app, three-writer benchmark, both prompts, seven PDFs, reference questions and frozen slide evidence. The source and evidence derive from Maya_3_features at 1ebb9979f04d465a9e30bec06dc03d2c551e5114. No separate checkout is required.

## Start on Windows

Use Git, Python 3.12 and PowerShell. Run from the project root after cloning.

~~~powershell
git clone --depth 1 --branch Abdullah --single-branch https://github.com/Mayaa722/AI_Smart_and_Safe_Campus.git
cd AI_Smart_and_Safe_Campus
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/Scripts/python.exe -m pip install -r requirements.txt
./Start-Campus.ps1 setup
.venv/Scripts/python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('cross-encoder/nli-deberta-v3-small',revision='fa2804872c3b4bd748f38c0185cc85775361e735',local_dir='runs/checker',allow_patterns=['*.json','spm.model','model.safetensors'])"
.venv/Scripts/python.exe -m smartcampus.local_checker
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

Use Abdullah for research and Mohamed_Montasser for backend integration. These are separate implementations. Do not pool backend traffic with controlled results. The app starts on A. The benchmark runs both A and B per selected writer with separate records, the same frozen evidence and shared search. A always runs first, so raw timing may include warm-up effects.

Python checks structure and citations. A CPU DeBERTa model checks single-source text lines against cited slide text. It cannot validate diagrams, mathematical reasoning or solve quizzes. The Streamlit toggle controls this advisory review. Newly generated practice questions have unverified keys. Existing checked banks remain readable but new verified bank creation is paused. No local prediction triggers a rewrite or changes grading.

Install the pinned model above before writing. Weights are private to the machine. During the write stage the journal stores advisory results under local/ beside original writer/ records. Missing or ambiguous citations require review. Keep the old experiment folder separate when changing code because the manifest checks the source fingerprint.

## Where to look

| Path | Purpose |
|---|---|
| config/models.json | Only the three writers shown in Streamlit. Each has a provider, model ID, key variable and limits. |
| config/app.json | App defaults and legacy role names. Groq dispatch is blocked even with a key. |
| config/benchmark.json | Research writers, Gemini query preparation, paid Nemotron, paid Qwen solver profile, price assumptions and limits. |
| config/settings.json | Shared retrieval, chunking and generation settings. |
| data/lectures and data/testsets | Seven original PDFs and evaluation questions. |
| data/evidence | One portable archive per lecture with descriptions, images and matching vectors. No provider logs. |
| prompts and smartcampus/features | Prompts A and B, tutor, summaries and quiz generation. |
| smartcampus/evaluation | Controlled stages, offline checks, metrics and request journal. |
| runs | Local only. Keep outputs, indexes and billing records private. |

The Streamlit app and controlled benchmark have separate roles and billing paths. Selecting a writer in the app does not change the study. The app can use paid writer credits outside the benchmark limits. For the study use the benchmark commands below.

## What to check before spending

The offline check lists missing key names. Fill in .env locally. GEMINI_API_KEY rewrites questions and runs the Gemini writer. OPENAI_API_KEY and ANTHROPIC_API_KEY run Luna and Haiku. BENCHMARK_JUDGE_KEY is one restricted OpenRouter key shared by Nemotron and Qwen across all writers. No Groq key is needed. Set account spending controls. Never send keys in chat.

The benchmark pins Darkbloom on OpenRouter, disables fallback and caps routing at $0.06 input and $0.35 output per million tokens. Verify structured outputs, the served host, reasoning usage and receipts in the pilot. The program estimates spend before dispatch and pauses on missing usage, uncertain transport or limits. Provider invoices remain authoritative. Other apps and machines do not share this journal. Use one machine and one worker. Keep the same settings, prompts, paths and evidence throughout.

## Pilot only after funding and authorization

These commands send lecture content to providers and can spend money. Both prompts run automatically. No lecture argument means Data Analysis. Run one stage at a time. For the other writers use gpt-6-luna and gemini-3.5-flash-lite. After review add --lecture all to each stage. Reuse the same workspace to skip completed work.

~~~powershell
./Start-Campus.ps1 --stage write --writer claude-haiku-5-5 --live
./Start-Campus.ps1 --stage judge --writer claude-haiku-5-5 --live
./Start-Campus.ps1 --stage solve --writer claude-haiku-5-5 --live
~~~

The journal in runs/v2/controlled stores first answers and receipts. Per-lecture JSON files separate provisional reviews from final solver results. A quota pause can resume from saved work. After repeated deferrals inspect the quota before restarting the same command. If a request has an unknown outcome, reconcile it with the provider first. Do not delete the journal or treat missing scores as zero.

## Evidence and limitations

The seven slide sets match the PDF hashes. Existing visual descriptions are reused exactly. Setup verifies the saved slide and chunk fingerprints and the vector checksum before loading each index. The pinned snapshot explicitly records 15 page warnings in config/evidence_v2.json, including uneven table rows on Big Data pages 50 and 68. Check these against the slides. New or changed data is outside this exception.

The controlled run keeps C1 support, C2 coverage, C3 blind solving, C4 quiz review and C5 behaviour separate. Nemotron reviews are provisional. Run solve after judge. Both blind solvers must confirm the key and the review must pass. Missing evaluator responses leave the metric incomplete. Compare original outputs with application repairs off. Save errors and inspect refusals, cutoffs, cost and time alongside quality. No claim of fewer first-pass checks or higher quality.

Maya's upload includes summaries and quizzes but lacks paired V1 tutor records and individual judge labels. The extra 96 historical checks are budgeted separately and are not launched here. Obtain the matched records before comparing V1 and V2. Do not pool the two versions.
